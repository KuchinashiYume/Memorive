"""CorePipelineExecutor: runs a paper's nodes in order: document processing, card distillation,
card review, retrieval and analysis, writing each node's artifacts into the job folder (including
06_context_pack.pkl and 07_analysis.pkl). worker.py calls it for each job. A task of plan analysis_for_card
(card_analysis.py) runs 06 to 08 on a card another task delivered.
"""
from __future__ import annotations
from memorive.models.scheduling import scheduled

from copy import deepcopy
from dataclasses import asdict, dataclass, is_dataclass, replace
from enum import Enum
import hashlib
import json
import os
from pathlib import Path
import pickle
import shutil
import threading
from typing import Any, Callable, Mapping
import uuid

from memorive.documents.workflow.contracts import (
    ANALYSIS_FOR_CARD, Core_NODE_IDS, DATA_NODE, node_ids_for, plans_analysis, processing_plan,
    CoreArtifact,
    CoreExecutionContext,
    CoreExecutionResult,
)
from memorive.documents.workflow.model_bridge import CoreModelBridge
from memorive.documents.storage.files import keep_one, remove_file
from memorive.models.calls.ledger import execution_checkpoint
from memorive.documents.workflow.capacity import context_pack_budget, describe_capacity


def _is_chroma_hnsw_read_failure(error: Exception) -> bool:
    message = str(error).casefold()
    return (
        error.__class__.__module__.startswith("chromadb")
        and (
            "hnsw segment reader" in message
            or "error loading hnsw index" in message
            or ("collection" in message and ("does not exist" in message or "not found" in message))
        )
    )
from memorive.documents.workflow.segmented_distill import CoreSegmentedDistiller
from memorive.documents.workflow.task_controls import TaskControlStore
from memorive.documents.workflow.scheduling import PIPELINE_LANES
from memorive.platform import pickle_compat
from memorive.platform.naming import paper_id_of_source
from memorive.platform.folders import (
    document_artifact_path,
    document_folder,
    load_folder_management_policy,
)
from memorive.platform.language.source_preservation import (
    detect_source_language,
    normalize_source_language,
    validate_generated_language,
)


_EXECUTION_LOCK = threading.RLock()


def _jsonable(value: Any) -> Any:
    if is_dataclass(value):
        return {key: _jsonable(item) for key, item in asdict(value).items()}
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_jsonable(item) for item in value]
    return value


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        _jsonable(value),
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def _validate_context_pack_language(artifact: Mapping[str, Any], *, source_text: str, source_language: str) -> None:
    # Only the built-in retrieval vocabulary counts as metadata. The saved pack and its hash stay, and
    # every other field is still checked.
    from memorive.research.retrieval.structured_context import _FACET_SPECS
    content = _jsonable(artifact)
    user_question = content.get("question") if content.get("question_origin") == "user" else None
    for facet in content.get("pack", {}).get("query_facets", []):
        spec = _FACET_SPECS.get(facet.get("id"))
        if spec and facet.get("query_terms") == list(spec["terms"]):
            facet["query_terms"] = []
        elif user_question is not None and facet.get("query_terms") == [user_question.strip()]:
            facet["query_terms"] = []   # the question itself as the search terms of the direct-answer facet
    if user_question is not None:
        # A question the user asked of a card is their own words, in any language: the fields that copy it (the
        # question, and the signal words read from it) are input. Everything the app or a model wrote is checked.
        content["question"] = ""
        if isinstance(content.get("understanding"), dict):
            content["understanding"].update(question="", matched_signals=[])
    validate_generated_language(
        source_text=source_text,
        generated_text=_canonical_bytes(content).decode("utf-8"),
        source_language=source_language,
        artifact_name="ContextPack",
    )


def _validate_judgment_language(judgment: Mapping[str, Any], *, source_text: str, source_language: str) -> None:
    # debt.path is a local path the app made, not model prose: a Chinese Windows folder must not fail an
    # English review. The saved artifact keeps it; all other review content is checked.
    content = deepcopy(judgment)
    if isinstance(content.get("debt"), dict):
        content["debt"].pop("path", None)
    target = content.get("target")
    if isinstance(target, dict) and target.get("question_origin") == "user":
        target.pop("question", None)   # the user's own words, copied in by the app (card_analysis.py)
    validate_generated_language(
        source_text=source_text,
        generated_text=_canonical_bytes(content).decode("utf-8"),
        source_language=source_language,
        artifact_name="Judgment.json",
    )


def _validate_artifact_language(path: Path, *, artifact_kind: str, source_text: str, source_language: str) -> None:
    text = path.read_text(encoding="utf-8")
    if artifact_kind == "CORE_CONTEXT_PACK":
        _validate_context_pack_language(json.loads(text), source_text=source_text, source_language=source_language)
    elif artifact_kind == "CORE_JUDGMENT_REVIEW":
        _validate_judgment_language(json.loads(text), source_text=source_text, source_language=source_language)
    else:
        if artifact_kind == "CORE_CARD":
            # Omission tombstones keep the removed value, old app warnings included. Only those two known warning
            # values, in that audit field, are exempt; no card or evidence is rewritten.
            import re
            import yaml
            from memorive.documents.card_distillation.card import DANGER_UNKNOWN_KD, DANGER_UNKNOWN_FIELD
            fences = list(re.finditer(r"(?m)^---[ \t]*\r?$", text))
            if len(fences) >= 2 and fences[0].start() == 0:
                content = yaml.safe_load(text[fences[0].end():fences[1].start()])
                if isinstance(content, dict):
                    for omission in content.get("omissions") or []:
                        removed = omission.get("removed_value") if isinstance(omission, dict) else None
                        if isinstance(removed, dict) and removed.get("danger") in (DANGER_UNKNOWN_KD, DANGER_UNKNOWN_FIELD):
                            removed["danger"] = "Legacy application verification warning (original preserved)."
                    text = _canonical_bytes(content).decode("utf-8") + text[fences[1].end():]
        validate_generated_language(
            source_text=source_text, generated_text=text,
            source_language=source_language, artifact_name=artifact_kind,
        )


def _atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.parent / f".{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp"
    with temporary.open("xb") as stream:
        stream.write(_canonical_bytes(value) + b"\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def _atomic_pickle(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.parent / f".{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp"
    with temporary.open("xb") as stream:
        pickle.dump(value, stream, protocol=pickle.HIGHEST_PROTOCOL)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def default_analysis_question(source_name: str, source_language: str) -> str:
    language = normalize_source_language(source_language)
    synthetic = "synthetic_one_page_literature_test" in str(source_name).casefold()
    if language == "zh":
        if synthetic:
            return "这份合成文献报告了什么即时回忆差异？为什么该结果不能视为真实科学证据？"
        return "请概括该文献的主要研究问题、方法、结果与限制，并核对关键结论的证据锚点。"
    if language == "ja":
        if synthetic:
            return "この合成文献は即時再生のどのような差を報告し、なぜ実在する科学的証拠として扱えないのか。"
        return "この文献の主な研究課題、方法、結果、限界を要約し、主要な主張の証拠アンカーを確認してください。"
    if synthetic:
        return (
            "What immediate-recall difference does this synthetic paper report, and why "
            "must the result not be treated as real scientific evidence?"
        )
    return (
        "Summarize the paper's main research question, methods, results, and limitations, "
        "and verify the evidence anchors for its key claims."
    )


def _review_labels(source_language: str) -> dict[str, str]:
    language = normalize_source_language(source_language)
    return {
        "zh": {
            "title": "人工最终复核包",
            "input_sha": "输入 SHA256",
            "question": "问题",
            "model": "分析模型",
            "trace": "引文追溯",
            "rulings": "异源裁决数",
            "pending": "待人工处理",
            "draft": "分析草案",
            "boundary": "边界声明",
            "boundary_text": "自动化链路只生成建议、证据锚点与异源校核记录；不代替用户的最终科研判断。",
            "synthetic": "若输入明确标注为合成材料，其中数据不得视为真实科学证据。",
        },
        "en": {
            "title": "Human final review package",
            "input_sha": "Input SHA256",
            "question": "Question",
            "model": "Analysis model",
            "trace": "Citation trace",
            "rulings": "Cross-model rulings",
            "pending": "Items requiring human review",
            "draft": "Analysis draft",
            "boundary": "Boundary",
            "boundary_text": "The automated workflow provides suggestions, evidence anchors, and cross-model review records; it does not replace the user's final scientific judgment.",
            "synthetic": "When the input is explicitly synthetic, its data must not be treated as real scientific evidence.",
        },
        "ja": {
            "title": "人による最終確認パッケージ",
            "input_sha": "入力 SHA256",
            "question": "質問",
            "model": "分析モデル",
            "trace": "引用の追跡",
            "rulings": "異種モデルの判定数",
            "pending": "人による確認が必要な項目",
            "draft": "分析案",
            "boundary": "境界",
            "boundary_text": "自動処理は提案、証拠アンカー、異種モデルの確認記録のみを生成し、利用者の最終的な科学判断に代わるものではありません。",
            "synthetic": "入力が合成資料と明記されている場合、そのデータを実在する科学的証拠として扱ってはいけません。",
        },
    }.get(language, {"title":"Human final review package","input_sha":"Input SHA256","question":"Question","model":"Analysis model","trace":"Citation trace","rulings":"Cross-model rulings","pending":"Items requiring human review","draft":"Analysis draft","boundary":"Boundary","boundary_text":"Suggestions and evidence anchors do not replace scientific judgment.","synthetic":"Synthetic inputs are not real scientific evidence."})


def _question_shown(question: str, analysis: Any, source_language: str) -> str:
    """The question as the review package shows it. A question the user asked of a card is their own words, in any
    language; it is shown with the request, and the package, in the source's language, says so instead."""
    if getattr(analysis, "question_origin", "app") != "user":
        return question
    from memorive.research.analysis.types import _localized
    return _localized(source_language)["custom"]


def render_human_review(
    *,
    title: str,
    paper_id: str,
    source_sha256: str,
    question: str,
    analysis: Any,
    judgment: Mapping[str, Any],
    source_language: str,
    synthetic: bool,
) -> str:
    labels = _review_labels(source_language)
    # The notices below exist in zh, en and ja; a mixed or undetermined source gets the English ones, as its
    # labels and its analysis do.
    notice_language = normalize_source_language(source_language)
    if notice_language not in ("zh", "ja"):
        notice_language = "en"
    disputes = [row for row in judgment.get("rulings", []) if row.get("agrees") is False]
    omissions = judgment.get("omissions") or []
    prior_review_qualifications = tuple(getattr(analysis, "review_limitations", ()) or ())
    lines = [
        f"# {labels['title']}: {title}",
        "",
        f"- paper_id: `{paper_id}`",
        f"- {labels['input_sha']}: `{source_sha256}`",
        f"- {labels['question']}: {_question_shown(question, analysis, source_language)}",
        f"- {labels['model']}: `{analysis.analysis_model}`",
        f"- {labels['trace']}: {judgment.get('trace_resolved')}/{judgment.get('trace_total')}",
        f"- {labels['rulings']}: {len(judgment.get('rulings') or [])}",
        f"- {labels['pending']}: {len(judgment.get('deferred') or []) + len(disputes) + len(omissions) + len(prior_review_qualifications)}",
        "",
        f"## {labels['draft']}",
        "",
        analysis.render(language=source_language),
        "",
        f"## {labels['boundary']}",
        "",
        labels["boundary_text"],
    ]
    independence = judgment.get("independence")
    if independence in {"SAME_MODEL", "SAME_VENDOR", "VENDOR_UNKNOWN"}:
        notice = {
            "SAME_MODEL": {"zh": "核对分析用的是与分析相同的模型，独立性较低，请重点人工复核。",
                           "en": "The analysis was checked by the model that wrote it; the check is less independent. Review it with care.",
                           "ja": "分析と同じモデルで照合したため、独立性は低くなります。重点的に確認してください。"},
            "SAME_VENDOR": {"zh": "核对分析用的是与分析同一家的模型，独立性较低，请重点人工复核。",
                            "en": "The analysis was checked by a model of the same vendor; the check is less independent. Review it with care.",
                            "ja": "分析と同じ提供元のモデルで照合したため、独立性は低くなります。重点的に確認してください。"},
            "VENDOR_UNKNOWN": {"zh": "核对分析的模型认不出是哪一家，不能确认与分析模型相互独立，请重点人工复核。",
                               "en": "The vendor of the checking model is not known, so its independence from the analysis model is not confirmed. Review it with care.",
                               "ja": "照合したモデルの提供元が不明なため、分析モデルとの独立性を確認できません。重点的に確認してください。"},
        }[independence][notice_language]
        lines.extend(["", notice])
    if judgment.get("execution_status") == "SKIPPED":
        notice = {
            "zh": "核对分析已按设置跳过；尚未核验分析结论，须人工审核。",
            "en": "Analysis cross-check was disabled. The analysis remains unverified and requires human review.",
            "ja": "設定により分析の照合をスキップしました。分析結果は未検証であり、人による確認が必要です。",
        }[notice_language]
        lines.extend(["", notice])
    if disputes:
        heading = {"zh": "待核对的审核异议", "en": "Review findings requiring human attention", "ja": "人による確認が必要なレビュー指摘"}[notice_language]
        lines.extend(["", "## " + heading, ""])
        for row in disputes:
            lines.append(f"- [{row.get('i')}] {row.get('conclusion', '')}")
            lines.extend("  - " + str(item.get("detail", "")) for item in row.get("disputes", []))
    if omissions:
        from memorive.documents.workflow.analysis_omission import omission_notice
        lines.append(omission_notice(omissions, source_language))
    if synthetic:
        lines.append(labels["synthetic"])
    lines.append("")
    return "\n".join(lines)


def render_card_review(
    *, title: str, paper_id: str, source_sha256: str, card_check: Mapping[str, Any], source_language: str,
    synthetic: bool,
) -> str:
    """09 for a basic card: what the person checks when no analysis was made. Labels in the source's language
    (zh, ja, otherwise en), as render_human_review."""
    labels = _review_labels(source_language)
    language = normalize_source_language(source_language)
    if language not in ("zh", "ja"):
        language = "en"
    words = {
        "zh": {"check": "卡片核对", "CHECKED": "已核对", "SKIPPED_BY_USER": "已按设置跳过", "NOT_RECORDED": "未记录",
               "scope": "复核范围",
               "scope_text": "本任务按设置未做分析，只生成文献卡片。请对照原文复核卡片的字段和数值，卡片里标为未核实的地方重点看。",
               "skipped": "卡片核对已按设置跳过；卡片内容未经异源核对，须人工审核。"},
        "en": {"check": "Card check", "CHECKED": "Checked", "SKIPPED_BY_USER": "Skipped by setting",
               "NOT_RECORDED": "Not recorded", "scope": "What to review",
               "scope_text": "No analysis was made for this task, as set in the workflow; it produced the literature card only. Check the card's fields and numbers against the original, above all the parts marked unverified.",
               "skipped": "The card check was skipped by setting; the card was not cross-checked and requires human review."},
        "ja": {"check": "カードの照合", "CHECKED": "照合済み", "SKIPPED_BY_USER": "設定によりスキップ", "NOT_RECORDED": "記録なし",
               "scope": "確認の範囲",
               "scope_text": "設定により、このタスクでは分析を行わず文献カードだけを作成しました。カードの項目と数値を原文と照らし合わせ、未検証と示された箇所を重点的に確認してください。",
               "skipped": "設定によりカードの照合をスキップしました。カードは異種モデルで照合されておらず、人による確認が必要です。"},
    }[language]
    outcome = str(card_check.get("outcome") or "NOT_RECORDED")
    lines = [
        f"# {labels['title']}: {title}",
        "",
        f"- paper_id: `{paper_id}`",
        f"- {labels['input_sha']}: `{source_sha256}`",
        f"- {words['check']}: {words.get(outcome, words['NOT_RECORDED'])}",
        "",
        f"## {words['scope']}",
        "",
        words["scope_text"],
        "",
        f"## {labels['boundary']}",
        "",
        labels["boundary_text"],
    ]
    if outcome == "SKIPPED_BY_USER":
        lines.extend(["", words["skipped"]])
    if synthetic:
        lines.append(labels["synthetic"])
    lines.append("")
    return "\n".join(lines)


def _source_record(held: Mapping[str, Any] | None) -> dict[str, Any]:
    """The source field of the folder manifest: memo holds the original, or the app that does and where."""
    if not held:
        return {"held_by": "memo"}
    record = {k: held[k] for k in ("held_by", "item", "attachment", "library", "path", "sha256", "bytes") if k in held}
    if (held.get("bibliographic") or {}).get("doi"):
        record["doi"] = held["bibliographic"]["doi"]
    return record


@dataclass
class _PaperRun:
    """One paper's run through the workflow (CorePipelineExecutor._run_paper): the node steps in order,
    then listing, copying and finishing the products. A node already done reads its saved output.
    """

    # Set up by _run_paper.
    context: CoreExecutionContext
    completed: set[str]
    node_ids: tuple[str, ...]
    paper_id: str
    title: str
    stage_root: Path
    bridge: CoreModelBridge
    gateway_binding: Any
    release_lanes: Callable[[], None]
    mark: Callable[[str], None]
    start: Callable[..., None]
    # The task's processing plan (contracts.processing_plan): whether context, analysis and the judgment check
    # come between the admitted card and the human review.
    plan: dict[str, Any] | None = None
    analysis_planned: bool = True
    # The paper's source and its language.
    folder: Path | None = None
    source_rows: list[dict[str, Any]] | None = None
    source_text: str = ""
    source_language_evidence: dict[str, Any] | None = None
    source_language: str = ""
    question: str = ""
    # "user" for an analysis asked of a card (the user's words, any language); "app" for the workflow's question.
    question_origin: str = "app"
    # Effective after the task has claimed 02. A retry of 06 may explicitly use chunks alone.
    embedding: dict[str, Any] | None = None
    # What the nodes made.
    capabilities_distill_metrics: dict[str, Any] | None = None
    card_path: Path | None = None
    pack_pickle: Path | None = None
    pack_json: Path | None = None
    pack: Any = None
    context_pack_summary: dict[str, Any] | None = None
    retrieval: str | None = None
    # Why 06 read the chunks alone instead of the vectors (an analysis asked of a card; card_analysis.py).
    source_chunks_reason: str | None = None
    analysis_md: Path | None = None
    analysis: Any = None
    judgment_json: Path | None = None
    judgment: dict[str, Any] | None = None
    review_md: Path | None = None
    # How node 04 ran: checked, or skipped because the workflow or the task turned it off.
    card_check: dict[str, Any] | None = None
    # The products.
    artifact_specs: tuple | None = None
    source_document_text: str = ""
    artifacts: tuple[CoreArtifact, ...] | None = None


class CorePipelineExecutor:
    def __init__(
        self,
        *,
        validation_runner: Any,
        runtime_root: Path | str,
        task_control_store: TaskControlStore | None = None,
        interaction_sink: Any = None,
    ):
        self.validation_runner = validation_runner
        self.task_control_store = task_control_store
        self.interaction_sink = interaction_sink
        self.review_service = None
        self.runtime_root = Path(runtime_root).resolve(strict=False)
        self.folder_management_policy = load_folder_management_policy()
        self.sandbox_root = self.runtime_root / "sandbox"
        self.ops_root = self.runtime_root / "ops"
        self.chroma_root = self.runtime_root / "vector-store"
        self.chroma_dir = self.chroma_root / "chroma-sandbox-v2"
        for path in (self.sandbox_root, self.ops_root):
            path.mkdir(parents=True, exist_ok=True)
        self._bind_environment()

        self.chroma_startup_recovery = None

    def prepare_vector_store(self):
        # Before the first reader (including a resumed 06), never for a source-only task.
        from memorive.documents.processing import vector_component
        if not vector_component.available():
            raise RuntimeError("VECTOR_COMPONENT_REQUIRED")
        from memorive.documents.processing.chroma_durability import ensure_chroma_writable
        with _EXECUTION_LOCK:
            if self.chroma_startup_recovery is None:
                self.chroma_dir.mkdir(parents=True, exist_ok=True)
                self.chroma_startup_recovery = ensure_chroma_writable("sandbox")

    def keep_earlier_vectors(self, stopped=lambda: False) -> int:
        """Keep the vectors of papers an earlier version processed for the research search (chunk_vectors.py). A store
        that cannot be read is left as it is; those papers are searched by their words."""
        from memorive.documents.processing import vector_component
        if not vector_component.available():
            return 0
        from memorive.documents.processing.chunk_vectors import copy_from_chroma
        from memorive.platform.logs import log_error

        try:
            self.prepare_vector_store()
            return copy_from_chroma("sandbox", stopped=stopped)
        except Exception as error:  # noqa: BLE001 - jobs go on without it
            log_error("M1e", "旧向量未能另存给研究检索", context={"step": "copy", "error": f"{type(error).__name__}: {error}"})
            return 0

    def _bind_environment(self) -> None:
        values = {
            "MEMORIVE_VAULT_ROOT": str(self.runtime_root / "vault-disabled"),
            "MEMORIVE_DOCUMENT_PROCESSING_VAULT_ROOT": str(self.runtime_root / "vault-disabled"),
            "MEMORIVE_DOCUMENT_PROCESSING_SANDBOX_ROOT": str(self.sandbox_root),
            "MEMORIVE_OPS_ROOT": str(self.ops_root),
            "MEMORIVE_DOCUMENT_PROCESSING_CHROMA_ROOT": str(self.chroma_root),
            "MEMORIVE_DOCUMENT_PROCESSING_SANDBOX_CHROMA_DIR": str(self.chroma_dir),
            "MEMORIVE_MODEL_GATEWAY_CACHE_DIR": str(self.ops_root / "model_gateway_cache"),
            "MEMORIVE_RUNTIME_LOG_LOG_DIR": str(self.ops_root / "runtime_log"),
            "MEMORIVE_EVIDENCE_REVIEW_REPORT_DIR": str(self.ops_root / "evidence_review_reports"),
            "MEMORIVE_EVIDENCE_REVIEW_REPAIR_DIR": str(self.ops_root / "evidence_review_repairs"),
            "MEMORIVE_EVIDENCE_REVIEW_JUDGMENT_DEBT_DIR": str(self.ops_root / "evidence_review_judgment_debt"),
            "MEMORIVE_KNOWLEDGE_ADMISSION_LOG_DIR": str(self.ops_root / "knowledge_admission"),
            "MEMORIVE_RETRIEVAL_RERANK_ENABLED": "false",
            "MEMORIVE_DOCUMENT_PROCESSING_OCR_VIA_MODEL_GATEWAY_READY": "false",
        }
        os.environ.update(values)

        # Core's config reads its roots at import, which may happen before this runtime exists (the desktop
        # imports the segmented adapter first), so only those cached values are updated.
        from memorive.documents.processing import config as document_processing_config

        document_processing_config.VAULT_ROOT = Path(values["MEMORIVE_DOCUMENT_PROCESSING_VAULT_ROOT"])
        document_processing_config.OPS_ROOT = Path(values["MEMORIVE_OPS_ROOT"])
        document_processing_config.SANDBOX_ROOT = Path(values["MEMORIVE_DOCUMENT_PROCESSING_SANDBOX_ROOT"])
        document_processing_config.CHROMA_ROOT = Path(values["MEMORIVE_DOCUMENT_PROCESSING_CHROMA_ROOT"])

    @staticmethod
    def _resume_card(folder, stage_root, completed):
        seed_name = "05_admitted_card" if "05_CARD_ADMISSION" in completed else "03_card_seed"
        seed = stage_root / f"{seed_name}.md"
        if not seed.is_file():
            # Historical jobs predate job-local Card checkpoints.
            return CorePipelineExecutor._one(folder, "[Card]", ".md")
        binding_path = stage_root / f"{seed_name}_binding.json"
        binding = json.loads(binding_path.read_text(encoding="utf-8"))
        if _sha256_file(seed) != binding.get("sha256"):
            raise RuntimeError("CORE_CARD_CHECKPOINT_HASH_MISMATCH")
        name = CorePipelineExecutor._one(folder, "[CleanMD]", ".md").name.replace("[CleanMD]", "[Card]", 1)
        destination = stage_root / seed_name / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        if not destination.exists():
            shutil.copy2(seed, destination)
        if _sha256_file(destination) != binding["sha256"]:
            raise RuntimeError("CORE_CARD_CHECKPOINT_COPY_MISMATCH")
        return destination

    @staticmethod
    def _card_distill_revision(folder, context, node):
        """Keep a job's new Card separate from the previously admitted revision."""
        source_files = [
            CorePipelineExecutor._one(folder, "[CleanMD]", ".md"),
            CorePipelineExecutor._one(folder, "[Chunks]", ".jsonl"),
        ]
        root = context.run_root / "core_stages" / "03_card_revision"
        root.mkdir(parents=True, exist_ok=True)
        binding = {
            "schema_version": "MemoCardDistillRevision-v1",
            "job_id": context.job_id,
            "source_sha256": context.source_sha256,
            "profile_kind": node.get("profile_kind"),
            "execution_profile": deepcopy(node.get("execution_profile")),
            "source_files": {p.name: _sha256_file(p) for p in source_files},
        }
        binding_path = root / "source_binding.json"
        if binding_path.is_file():
            if json.loads(binding_path.read_text(encoding="utf-8")) != binding:
                raise RuntimeError("CARD_DISTILL_REVISION_BINDING_CONFLICT")
        else:
            _atomic_json(binding_path, binding)
        for source in source_files:
            destination = root / source.name
            if not destination.exists():
                temporary = root / f".{source.name}.{uuid.uuid4().hex}.tmp"
                shutil.copy2(source, temporary)
                os.replace(temporary, destination)
            if _sha256_file(destination) != binding["source_files"][source.name]:
                raise RuntimeError("CARD_DISTILL_REVISION_SOURCE_CONFLICT")
        return root

    @staticmethod
    def _paper_id(context: CoreExecutionContext) -> str:
        # No surname-and-year id before the bibliography is confirmed: a neutral id from the content, with
        # nothing internal in file names. A later rename goes through the registry and binding migration.
        return paper_id_of_source(context.source_sha256)

    @staticmethod
    def _question(context: CoreExecutionContext, source_language: str) -> str:
        return default_analysis_question(context.source_name, source_language)

    def _paper_folder(self, paper_id: str, *, required: bool = True) -> Path | None:
        root = self.sandbox_root / "文献库"
        matches = (
            sorted(path for path in root.iterdir() if path.is_dir() and path.name.startswith(f"[{paper_id}]"))
            if root.is_dir()
            else []
        )
        if not matches and not required:
            return None
        if len(matches) != 1:
            raise RuntimeError(f"Core_PAPER_FOLDER_CARDINALITY:{paper_id}:{len(matches)}")
        return matches[0]

    @staticmethod
    def _one(folder: Path, prefix: str, suffix: str | None = None) -> Path:
        matches = [path for path in folder.iterdir() if path.is_file() and path.name.startswith(prefix)]
        if suffix is not None:
            matches = [path for path in matches if path.name.endswith(suffix)]
        if len(matches) != 1:
            raise RuntimeError(f"Core_ARTIFACT_CARDINALITY:{prefix}:{len(matches)}")
        return matches[0]

    def _load_chunks(self, folder: Path, paper_id: str) -> tuple[list[dict[str, Any]], dict[str, str]]:
        rows = []
        for line in self._one(folder, "[Chunks]", ".jsonl").read_text(encoding="utf-8").split("\n"):
            if line.strip():
                row = json.loads(line)
                if row.get("paper_id") != paper_id or not row.get("chunk_id") or not row.get("text"):
                    raise RuntimeError("Core_CHUNK_CONTRACT_INVALID")
                rows.append(row)
        mapping = {row["chunk_id"]: row["text"] for row in rows}
        if not rows or len(mapping) != len(rows):
            raise RuntimeError("Core_CHUNK_SET_INVALID")
        return rows, mapping

    def _document_processing_complete(self, paper_id: str) -> bool:
        folder = self._paper_folder(paper_id, required=False)
        if folder is None:
            return False
        try:
            rows, texts = self._load_chunks(folder, paper_id)
            self._one(folder, "[CleanMD]", ".md")
            chunks_path = self._one(folder, "[Chunks]", ".jsonl")
            from memorive.documents.processing.chroma_durability import (
                ERROR_CODE,
                inspect_chroma_restart_durability,
                recover_embedding_checkpoint,
            )

            checkpoint = recover_embedding_checkpoint(chunks_path, target="sandbox")
            if checkpoint.get("status") == "READY":
                return checkpoint.get("chunk_count") == len(rows)
            if inspect_chroma_restart_durability("sandbox").get("status") == ERROR_CODE:
                return False
            import chromadb
            from memorive.documents.processing.config import COLLECTION

            client = chromadb.PersistentClient(path=str(self.chroma_dir))
            try:
                collection = client.get_collection(COLLECTION["sandbox"])
                stored = collection.get(where={"paper_id": paper_id}, include=["documents"])
            finally:
                client.close()
            # Ids are sequence numbers; after another conversion they are the same over other text.
            return dict(zip(stored["ids"], stored["documents"])) == texts
        except Exception:
            return False

    def _document_processing_query_readiness(self, paper_id: str) -> dict[str, Any]:
        """Once Chroma has saved its index, a later process needs every index file
        (inspect_chroma_restart_durability), so the collection's segment is checked as well as the live API
        before node 02 claims restart-safe retrieval.
        """
        from memorive.documents.processing.chroma_durability import (
            embedding_checkpoint_status,
            ensure_chroma_writable,
            inspect_chroma_restart_durability,
        )
        from memorive.documents.processing.config import COLLECTION

        collection_name = COLLECTION["sandbox"]
        folder = self._paper_folder(paper_id)
        assert folder is not None
        chunks_path = self._one(folder, "[Chunks]", ".jsonl")
        checkpoint = embedding_checkpoint_status(chunks_path, target="sandbox")
        disk_state = inspect_chroma_restart_durability("sandbox")
        if checkpoint.get("status") == "READY":
            recovery = (
                ensure_chroma_writable("sandbox")
                if disk_state.get("status") == "CHROMA_HNSW_INDEX_NOT_RESTART_DURABLE"
                else {"action": "UNCHANGED"}
            )
            return {
                "status": "READY",
                "paper_id": paper_id,
                "storage_mode": "DURABLE_EMBEDDING_CHECKPOINT_WITH_DOCUMENT_SIDECAR",
                "checkpoint_source": checkpoint.get("source"),
                "chunk_count": checkpoint.get("chunk_count"),
                "chroma_restart_status": disk_state.get("status"),
                "chroma_recovery_action": recovery.get("action"),
                "chroma_recovery_receipt": recovery.get("receipt"),
            }
        if disk_state.get("status") == "CHROMA_HNSW_INDEX_NOT_RESTART_DURABLE":
            return {
                "status": "DEGRADED_SIDECAR_FALLBACK_REQUIRED",
                "paper_id": paper_id,
                "reason_code": "CHROMA_HNSW_INDEX_NOT_RESTART_DURABLE",
                "missing_index_files": disk_state.get("missing_index_files", []),
            }
        import chromadb
        client = chromadb.PersistentClient(path=str(self.chroma_dir))
        collection = client.get_collection(collection_name)
        try:
            sample = collection.peek(limit=1)
        except Exception as error:
            if not _is_chroma_hnsw_read_failure(error):
                raise
            return {
                "status": "DEGRADED_SIDECAR_FALLBACK_REQUIRED",
                "paper_id": paper_id,
                "reason_code": "CHROMA_HNSW_INDEX_UNREADABLE",
            }
        finally:
            client.close()
        return {
            "status": "READY",
            "paper_id": paper_id,
            "sample_count": len(sample.get("ids") or []),
        }

    def _document_processing_document_complete(self, paper_id: str) -> bool:
        """Node 01 only: ingest to chunking."""
        folder = self._paper_folder(paper_id, required=False)
        if folder is None:
            return False
        try:
            from memorive.documents.processing.ocr_page_rescue import declined_ocr_pages

            rows, _mapping = self._load_chunks(folder, paper_id)
            raw = self._one(folder, "[RawMD]", ".md")
            if declined_ocr_pages(raw.read_text(encoding="utf-8-sig")):
                return False
            self._one(folder, "[CleanMD]", ".md")
            return bool(rows)
        except Exception:
            return False

    @staticmethod
    def _artifact(
        *, artifact_id: str, kind: str, path: Path, display_name: str
    ) -> CoreArtifact:
        return CoreArtifact(
            artifact_id=artifact_id,
            kind=kind,
            path=path,
            sha256=_sha256_file(path),
            display_name=display_name,
        )

    @staticmethod
    def _copy(source: Path, destination: Path, *, original: bool = False) -> Path:
        """original: the paper's original, which the product shares with the working copy (files.keep_one)."""
        execution_checkpoint()
        destination.parent.mkdir(parents=True, exist_ok=True)
        if original:
            keep_one(source, destination)
            return destination
        if destination.is_file() and _sha256_file(destination) == _sha256_file(source):
            return destination
        temporary = destination.parent / f".{destination.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp"
        shutil.copy2(source, temporary)
        execution_checkpoint()
        os.replace(temporary, destination)
        return destination

    @scheduled('LITERATURE', pipeline=True)
    def execute(
        self,
        context: CoreExecutionContext,
        *,
        completed_node_ids: tuple[str, ...],
        on_node_completed: Callable[[str, int], None],
    ) -> CoreExecutionResult:
        # Roots are profile-wide and checked under a short binding lock. Model
        # routing is context-local; different papers may occupy different lanes.
        with _EXECUTION_LOCK:
            self._bind_environment()
        with PIPELINE_LANES.paper((str(self.runtime_root), context.source_sha256)):
            return self._run_paper(context, completed_node_ids, on_node_completed)

    def _run_paper(
        self,
        context: CoreExecutionContext,
        completed_node_ids: tuple[str, ...],
        on_node_completed: Callable[[str, int], None],
    ) -> CoreExecutionResult:
        """Run the paper's nodes in order while execute holds the paper's lane. A node listed in
        completed_node_ids is not run again; its saved output is read back instead."""
        execution_checkpoint()
        completed = set(completed_node_ids)
        node_ids=node_ids_for(context.workflow_definition)
        paper_id = self._paper_id(context)
        title = Path(context.source_name).stem
        stage_root = context.run_root / "core_stages"
        stage_root.mkdir(parents=True, exist_ok=True)
        bridge = CoreModelBridge(
            workflow_config=context.workflow_config,
            validation_runner=self.validation_runner,
            evidence_root=context.run_root / "model_calls",
            node_override_provider=(
                (
                    lambda node_id: self.task_control_store.overrides(context.job_id).get(
                        node_id, {}
                    )
                )
                if self.task_control_store is not None
                else None
            ),
        )

        import memorive.models.gateway.gateway as gateway_module

        gateway_binding = gateway_module.gateway_scope(bridge)
        gateway_binding.__enter__()
        held_lanes = {}

        def release_lanes():
            for key, lock in list(held_lanes.items()):
                PIPELINE_LANES.leave(key, lock)
                held_lanes.pop(key)

        def mark(node_id: str) -> None:
            execution_checkpoint()
            if node_id in completed:
                return
            on_node_completed(node_id, node_ids.index(node_id) + 1)
            completed.add(node_id)
            if node_id in held_lanes:
                PIPELINE_LANES.leave(node_id, held_lanes.pop(node_id))

        def start(*node_ids: str) -> None:
            execution_checkpoint()
            release_lanes()
            from memorive.models.scheduling import execution_activity
            pending = [node_id for node_id in node_ids if node_id not in completed]
            if not pending:
                return
            # Claim each node only at its own execution boundary.
            execution_activity('WAITING', pending[0])
            for node_id in pending:
                while True:
                    held_lanes[node_id] = PIPELINE_LANES.enter(node_id)
                    started = (self.task_control_store.mark_started(context.job_id, node_id,
                        pause_callback=lambda: execution_activity('PAUSED_BEFORE', node_id))
                        if self.task_control_store is not None else {'status':'PASS'})
                    if started['status'] != 'PAUSED':
                        break
                    release_lanes()
                    execution_checkpoint()
            bridge.active_node_id = pending[0]
            execution_activity('RUNNING', pending[0])

        run = _PaperRun(
            context=context, completed=completed, node_ids=node_ids, paper_id=paper_id, title=title,
            stage_root=stage_root, bridge=bridge, gateway_binding=gateway_binding,
            release_lanes=release_lanes, mark=mark, start=start,
            plan=processing_plan(context.workflow_definition),
            analysis_planned=plans_analysis(context.workflow_definition),
        )
        try:
            if run.plan["kind"] == ANALYSIS_FOR_CARD:
                return self._run_card_analysis(run)
            self._ingest_document(run)
            self._prepare_data_review(run)
            self._read_source_language(run)
            self._embed_chunks(run)
            self._distill_card(run)
            self._review_and_admit_card(run)
            self._card_ready(run)
            # A basic-card task has no context, analysis or judgment check; every task ends with the human review.
            if run.analysis_planned:
                self._build_context_pack(run)
                self._load_context_pack(run)
                self._analyze(run)
                self._cross_check_judgment(run)
            self._write_human_review(run)
            self._deliver(run)
            return self._finish_paper(run)
        finally:
            run.release_lanes()
            run.gateway_binding.__exit__(None, None, None)

    def _run_card_analysis(self, run: _PaperRun) -> Any:
        """A question asked of a card another task delivered (plan analysis_for_card): 06, 07 and 08 on the card
        and chunks the worker copied into this task's folder, the human review of that analysis (09), then this
        task's own products."""
        self._read_card_analysis_input(run)
        self._build_context_pack(run)
        self._load_context_pack(run)
        self._analyze(run)
        self._cross_check_judgment(run)
        self._write_human_review(run)
        self._deliver(run)
        return self._finish_paper(run)

    def _read_card_analysis_input(self, run: _PaperRun) -> None:
        """The checked copies of the card and its chunks (card_analysis.stage_input), the paper's language from those
        chunks, and the user's question word for word. The paper id is the one the chunks carry, which an older task
        may have named otherwise. Nothing is read from the paper's processing folder, which may hold a newer card."""
        from memorive.documents.workflow.card_analysis import CARD_FILE, CHUNKS_FILE, INPUT_FOLDER
        from memorive.platform.language.source import describe
        asked = run.context.card_analysis
        if not isinstance(asked, Mapping):
            raise RuntimeError("Core_CARD_ANALYSIS_INPUT_MISSING")
        run.folder = run.stage_root / INPUT_FOLDER
        run.card_path = run.folder / CARD_FILE
        with (run.folder / CHUNKS_FILE).open(encoding="utf-8") as stream:
            first = json.loads(stream.readline())
        run.paper_id = str(first.get("paper_id") or "")
        run.source_rows, texts = self._load_chunks(run.folder, run.paper_id)
        run.source_text = "\n".join(texts.values())
        run.source_language_evidence = describe(run.source_text)
        run.source_language = run.source_language_evidence["language"]
        run.question = asked["user_question"]
        run.question_origin = asked["question_origin"]
        run.embedding = run.bridge.effective_node("02_CHUNK_EMBEDDING")
        if self.task_control_store is not None:
            effective = self.task_control_store.effective_workflow_config(run.context.job_id, run.context.workflow_config)
            run.bridge.nodes["06_CONTEXT_PACK"] = effective["nodes"]["06_CONTEXT_PACK"]

    def _vector_store_holds(self, paper_id: str, texts: Mapping[str, str]) -> bool:
        """The vector store holds exactly these chunks of the paper (ids and text). Another version of the paper,
        processed later, replaces them: its vectors would point at other text."""
        try:
            import chromadb
            from memorive.documents.processing.config import COLLECTION
            client = chromadb.PersistentClient(path=str(self.chroma_dir))
            try:
                stored = client.get_collection(COLLECTION["sandbox"]).get(where={"paper_id": paper_id},
                                                                          include=["documents"])
            finally:
                client.close()
        except Exception:  # noqa: BLE001 - a store that cannot be read holds nothing usable
            return False
        return dict(zip(stored["ids"], stored["documents"])) == dict(texts)

    def _ingest_document(self, run: _PaperRun) -> None:
        """01: parse the paper into its processing folder unless that is done, then check the folder's files."""
        if "01_DOCUMENT_INGEST" not in run.completed:
            run.start("01_DOCUMENT_INGEST")
            if not self._document_processing_document_complete(run.paper_id):
                from memorive.documents.processing import run_document_processing

                result = run_document_processing(
                    run.context.source_path,
                    data_ownership="self",
                    doc_type="literature",
                    paper_id=run.paper_id,
                    title=run.title,
                    target="sandbox",
                    source_is_kept=True,  # the inbox's copy (worker.source_path)
                )
                _atomic_json(run.stage_root / "01_document_processing.json", result)
                if result.status != "completed":
                    raise RuntimeError(
                        f"DOCUMENT_PROCESSING_FAILED:{result.stopped_at}:{result.error_type}:{result.error_message}"
                    )
            if not self._document_processing_document_complete(run.paper_id):
                raise RuntimeError("DOCUMENT_PROCESSING_OUTPUT_VERIFICATION_FAILED")
            if self.review_service is not None:
                self.review_service.structure.prepare(run.context,self._paper_folder(run.paper_id))
            run.mark("01_DOCUMENT_INGEST")

        if not self._document_processing_document_complete(run.paper_id):
            raise RuntimeError("DOCUMENT_PROCESSING_CHECKPOINT_ARTIFACTS_MISSING")

    def _prepare_data_review(self, run: _PaperRun) -> None:
        """Find the paper's folder; give the raw text to the data review and run or skip its node."""
        run.folder = self._paper_folder(run.paper_id)
        assert run.folder is not None
        if DATA_NODE in run.node_ids:
            if self.review_service is None:
                raise RuntimeError('REVIEW_SERVICE_REQUIRED')
            self.review_service.prepare_raw(run.context,self._one(run.folder,'[RawMD]','.md'))
            if DATA_NODE not in run.completed:
                run.start(DATA_NODE)
                effective=run.context.workflow_config['nodes'][DATA_NODE].copy()
                if self.task_control_store:
                    effective.update(self.task_control_store.overrides(run.context.job_id).get(DATA_NODE,{}))
                self.review_service.data(run.context,enabled=effective.get('enabled',True))
                run.mark(DATA_NODE)
            elif self.review_service.store.get(run.context.job_id)['data_state']=='WAITING_INPUT':
                self.review_service.data(run.context,enabled=run.context.workflow_config['nodes'][DATA_NODE].get('enabled',True))

    def _read_source_language(self, run: _PaperRun) -> None:
        """Read the chunks, detect the source language and write the analysis question in that language."""
        run.source_rows, source_chunk_texts = self._load_chunks(run.folder, run.paper_id)
        run.source_text = "\n".join(source_chunk_texts.values())
        from memorive.platform.language.source import describe
        run.source_language_evidence = describe(run.source_text)
        run.source_language = run.source_language_evidence['language']
        if not run.analysis_planned:
            return
        run.question = self._question(run.context, run.source_language)
        validate_generated_language(
            source_text=run.source_text,
            generated_text=run.question,
            source_language=run.source_language,
            artifact_name="Analysis question",
        )

    def _embed_chunks(self, run: _PaperRun) -> None:
        """02: embed the chunks and record that the vector store can answer queries."""
        if "02_CHUNK_EMBEDDING" not in run.completed:
            run.start("02_CHUNK_EMBEDDING")
        run.embedding = run.bridge.effective_node("02_CHUNK_EMBEDDING")
        if self.task_control_store is not None and run.analysis_planned:
            effective = self.task_control_store.effective_workflow_config(run.context.job_id, run.context.workflow_config)
            run.bridge.nodes["06_CONTEXT_PACK"] = effective["nodes"]["06_CONTEXT_PACK"]
        if "02_CHUNK_EMBEDDING" in run.completed:
            return
        if not run.embedding["enabled"]:
            _atomic_json(run.stage_root / "02_chunk_embedding.json", {
                "status": "SKIPPED", "reason": "EMBEDDING_DISABLED", "paper_id": run.paper_id,
                "chunk_count": len(run.source_rows),
            })
        else:
            self.prepare_vector_store()
            if not self._document_processing_complete(run.paper_id):
                from memorive.documents.processing import embed_from_chunks

                chunks_path = self._one(run.folder, "[Chunks]", ".jsonl")
                result = embed_from_chunks(chunks_path, target="sandbox")
                _atomic_json(run.stage_root / "02_chunk_embedding.json", result)
                if result.status != "completed":
                    raise RuntimeError(
                        f"CHUNK_EMBEDDING_FAILED:{result.error_type}:{result.error_message}"
                    )
            if not self._document_processing_complete(run.paper_id):
                raise RuntimeError("CHUNK_EMBEDDING_OUTPUT_VERIFICATION_FAILED")
            _atomic_json(
                run.stage_root / "02_embedding_query_readiness.json",
                self._document_processing_query_readiness(run.paper_id),
            )
        run.mark("02_CHUNK_EMBEDDING")

    def _distill_card(self, run: _PaperRun) -> None:
        """03: distill the evidence card from the paper, or read back the saved card; keep the long-document
        distillation metrics."""
        run.folder = self._paper_folder(run.paper_id)
        assert run.folder is not None

        capabilities_evidence_root = run.context.run_root / "long_document_segmented_distill"
        capabilities_summary_path = capabilities_evidence_root / "segmented_distill_summary.json"
        run.capabilities_distill_metrics = (
            json.loads(capabilities_summary_path.read_text(encoding="utf-8"))
            if capabilities_summary_path.is_file()
            else {}
        )
        run.card_path = self._resume_card(run.folder, run.stage_root, run.completed) if "03_CARD_DISTILL" in run.completed else None
        if "03_CARD_DISTILL" not in run.completed:
            run.start("03_CARD_DISTILL")
            effective_workflow_config = (
                self.task_control_store.effective_workflow_config(
                    run.context.job_id, run.context.workflow_config
                )
                if self.task_control_store is not None
                else run.context.workflow_config
            )
            segmented_distiller = CoreSegmentedDistiller(
                workflow_config=effective_workflow_config,
                evidence_root=capabilities_evidence_root,
            )
            distill_folder = self._card_distill_revision(
                run.folder, run.context,
                effective_workflow_config.get("nodes", {}).get("03_CARD_DISTILL", {}),
            )
            result = segmented_distiller.distill(
                distill_folder,
                target="sandbox",
                overwrite=False,
            )
            run.capabilities_distill_metrics = deepcopy(segmented_distiller.last_metrics)
            _atomic_json(
                run.stage_root / "03_distill.json",
                {"core_result": result, "long_document": run.capabilities_distill_metrics},
            )
            if result.status != "completed" or not result.card_path:
                raise RuntimeError(
                    f"Core_EVIDENCE_EXTRACTION_FAILED:{result.error_type}:{result.error_message}"
                )
            run.card_path = Path(result.card_path)
            seed = run.stage_root / "03_card_seed.md"
            if not seed.exists():
                shutil.copy2(run.card_path, seed)
            _atomic_json(run.stage_root / "03_card_seed_binding.json", {
                "sha256": _sha256_file(seed), "source_sha256": run.context.source_sha256,
                "node_id": "03_CARD_DISTILL", "job_id": run.context.job_id})
            run.mark("03_CARD_DISTILL")
        assert run.card_path is not None

    def _review_and_admit_card(self, run: _PaperRun) -> None:
        """04 and 05: cross-check the card, admit it and keep the admitted card."""
        if not {"04_CARD_CROSS_CHECK", "05_CARD_ADMISSION"}.issubset(run.completed):
            run.start("04_CARD_CROSS_CHECK")
            from memorive.documents.workflow.card_review import _publish, review_card_revision
            seed = run.stage_root / "03_card_seed.md"
            review_input = seed if seed.is_file() else run.card_path
            # Keep the original Card basename for the core readers.
            if seed.is_file():
                named_seed = run.stage_root / run.card_path.name
                if not named_seed.exists():
                    shutil.copy2(seed, named_seed)
                review_input = named_seed
            def before_admission():
                run.mark("04_CARD_CROSS_CHECK")
                run.start("05_CARD_ADMISSION")
            # Node 04 may be turned off in the workflow settings: the card is then admitted unchecked.
            reviewer = None
            checked = run.bridge.node_enabled("04_CARD_CROSS_CHECK")
            if not checked:
                from memorive.documents.card_review.grading import admit_unreviewed as reviewer
            overrides = (self.task_control_store.overrides(run.context.job_id)
                         if self.task_control_store is not None else {})
            card_check = {"outcome": "CHECKED" if checked else "SKIPPED_BY_USER",
                          "chosen_in": "TASK" if "enabled" in overrides.get("04_CARD_CROSS_CHECK", {}) else "WORKFLOW"}
            run.card_path = review_card_revision(review_input, run.folder, run.stage_root,
                                            reviewer=reviewer, before_publish=before_admission,
                                            card_check=card_check)
            admitted_seed = run.stage_root / "05_admitted_card.md"
            receipt = json.loads((run.stage_root / "04_05_review_admission.json").read_text(encoding="utf-8"))
            admitted = run.card_path.read_bytes()
            expected = receipt["card_sha256"]
            if hashlib.sha256(admitted).hexdigest().upper() != expected:
                raise RuntimeError("Core_ADMITTED_CARD_CHECKPOINT_CONFLICT")
            if not admitted_seed.exists():
                _publish(admitted, admitted_seed)
            elif _sha256_file(admitted_seed) != expected:
                raise RuntimeError("Core_ADMITTED_CARD_CHECKPOINT_CONFLICT")
            _atomic_json(run.stage_root / "05_admitted_card_binding.json", {
                "sha256": expected, "source_sha256": run.context.source_sha256,
                "node_id": "05_CARD_ADMISSION", "job_id": run.context.job_id})
            run.mark("04_CARD_CROSS_CHECK")
            run.mark("05_CARD_ADMISSION")

    def _card_ready(self, run: _PaperRun) -> None:
        """Tell the data review the admitted card is ready (it looks for numbers the card left out)."""
        if DATA_NODE in run.node_ids and self.review_service:
            self.review_service.card_ready(run.context,run.card_path,source_rows=run.source_rows)

    def _build_context_pack(self, run: _PaperRun) -> None:
        """06: retrieve the paper's chunks for the question and pack them within the analysis model's context
        budget."""
        run.pack_pickle = run.stage_root / "06_context_pack.pkl"
        run.pack_json = run.stage_root / "06_context_pack.json"
        if "06_CONTEXT_PACK" not in run.completed:
            run.start("06_CONTEXT_PACK")
            from memorive.research.retrieval import retrieve_candidates, understand_query

            understood = understand_query(run.question)
            # Document analysis needs the paper's methods, results, conclusions and source qualifications.
            rows, chunk_texts = self._load_chunks(run.folder, run.paper_id)
            from memorive.research.retrieval.candidate_retrieval import _frontmatter_from_bytes
            from memorive.research.retrieval.document_context import (
                bind_document_card, document_candidates,
                document_candidates_from_sidecar,
            )
            try:
                card_bytes = run.card_path.read_bytes()
            except OSError as exc:
                raise RuntimeError('Core_CONTEXT_CARD_UNREADABLE') from exc
            card_for_context = _frontmatter_from_bytes(card_bytes)
            if not card_for_context:
                raise RuntimeError('Core_CONTEXT_CARD_UNREADABLE')
            card_for_context = bind_document_card(
                card_for_context, run.paper_id,
                hashlib.sha256(card_bytes).hexdigest(),
            )
            if card_for_context.get("review_status") != "active":
                raise RuntimeError("Core_CONTEXT_CARD_NOT_ADMITTED")
            context = run.bridge.nodes["06_CONTEXT_PACK"]
            if run.plan["kind"] == ANALYSIS_FOR_CARD:
                run.source_chunks_reason = context.get("source_chunks_reason") or (
                    "EMBEDDING_OFF" if not run.embedding["enabled"] else None)
                if (run.source_chunks_reason is None and context.get("configuration_source") != "SOURCE_CHUNKS"
                        and not self._vector_store_holds(run.paper_id, chunk_texts)):
                    run.source_chunks_reason = "VECTOR_STORE_HOLDS_OTHER_CHUNKS"
            if (not run.embedding["enabled"] or context.get("configuration_source") == "SOURCE_CHUNKS"
                    or run.source_chunks_reason is not None):
                retrieval = "SOURCE_CHUNKS"
                candidates = document_candidates_from_sidecar(rows, card_for_context, run.paper_id)
            else:
                self.prepare_vector_store()
                try:
                    candidates = retrieve_candidates(
                        run.question, understood.strategy, target="sandbox", paper_id=run.paper_id,
                    )
                except Exception as retrieval_error:
                    if not _is_chroma_hnsw_read_failure(retrieval_error):
                        raise
                    retrieval = "HNSW_FALLBACK"
                    candidates = document_candidates_from_sidecar(
                        rows, card_for_context, run.paper_id, hnsw_fallback=True
                    )
                else:
                    retrieval = "VECTOR"
                    # Similarity sets priority. Keep every eligible chunk in scope.
                    candidates = document_candidates(candidates, rows, card_for_context)
            effective_workflow_config = (
                self.task_control_store.effective_workflow_config(
                    run.context.job_id, run.context.workflow_config
                )
                if self.task_control_store is not None
                else run.context.workflow_config
            )
            analysis_node = effective_workflow_config.get("nodes", {}).get(
                "07_ANALYSIS", {}
            )
            capacity = describe_capacity(
                profile_kind=analysis_node.get("profile_kind"),
                execution_profile=analysis_node.get("execution_profile"),
                node_requested_output_tokens=65_536,
            )
            # The existing estimator on the real rendered prompt; no invented reasoning or margin constants.
            from memorive.research.retrieval.context_pack import _cfg, _estimate_tokens
            from memorive.research.analysis.analysis import build_payload
            from types import SimpleNamespace

            estimator = _cfg()
            candidate_tokens = sum(
                _estimate_tokens(row.text, estimator['token_ratio'],
                                 estimator['overhead_per_block'])
                for row in candidates.candidates
            )
            from memorive.research.retrieval.review_qualifications import card_review_qualifications, render_review_context
            review_text = render_review_context(card_review_qualifications(card_for_context, paper_id=run.paper_id))
            candidate_tokens += _estimate_tokens(review_text, estimator['token_ratio'], 0) if review_text else 0
            empty_payload = build_payload(SimpleNamespace(blocks=()), run.question,
                                          output_language=run.source_language)
            prompt_tokens = sum(
                _estimate_tokens(row.get('content', ''), estimator['token_ratio'], 0)
                for row in empty_payload.get('messages', ())
            )
            pack_budget = context_pack_budget(
                capacity, prompt_reserve_tokens=prompt_tokens,
                candidate_estimated_tokens=candidate_tokens,
                prompt_measurement_source='ACTUAL_RENDERED_PROMPT_WITH_EXISTING_RETRIEVAL_ESTIMATOR',
            )
            from memorive.research.retrieval.structured_context import build_structured_context_pack
            run.pack = build_structured_context_pack(
                candidates, run.question, card=card_for_context, chunks=rows,
                strategy=understood.strategy, retrieval_mode='single_paper_extraction',
                token_hard_limit=pack_budget['token_hard_limit'],
            )
            rows, chunk_texts = self._load_chunks(run.folder, run.paper_id)
            block_ids = [block.source.get("chunk_id") for block in run.pack.blocks]
            if (
                getattr(candidates, "scope_mode", None) != "paper_id"
                or getattr(candidates, "scope_paper_id", None) != run.paper_id
                or not block_ids
                or len(set(block_ids)) != len(block_ids)
                or any(chunk_id not in chunk_texts for chunk_id in block_ids)
                or run.pack.estimated_tokens > run.pack.token_hard_limit
            ):
                raise RuntimeError("CORE_CONTEXT_PACK_CONTRACT_FAILED")
            _atomic_pickle(run.pack_pickle, run.pack)
            context_pack_artifact = {
                    **({"question_origin": run.question_origin} if run.question_origin == "user" else {}),
                    "question": run.question,
                    "source_language": run.source_language,
            "source_language_evidence": run.source_language_evidence,
                    "understanding": understood,
                    "candidates": candidates,
                    "pack": run.pack,
                    "summary": {
                        "chunk_count": len(rows),
                        "block_count": len(run.pack.blocks),
                        "estimated_tokens": run.pack.estimated_tokens,
                        "token_hard_limit": run.pack.token_hard_limit,
                        "paper_id": run.paper_id,
                        "chunk_ids": block_ids,
                        "retrieval": retrieval,
                        "embedding_profile_source_node_id": "02_CHUNK_EMBEDDING" if retrieval != "SOURCE_CHUNKS" else None,
                        "capacity": capacity,
                        "pack_budget": pack_budget,
                        "truncated": run.pack.truncated,
                        "original_estimated_tokens": run.pack.original_estimated_tokens,
                        "retained_estimated_tokens": run.pack.estimated_tokens,
                        "dropped_evidence_block_count": run.pack.dropped_evidence_block_count,
                        "dropped_reason_counts": run.pack.dropped_reason_counts,
                        **({"source_chunks_reason": run.source_chunks_reason}
                           if run.plan["kind"] == ANALYSIS_FOR_CARD else {}),
                    },
                }
            _validate_context_pack_language(
                context_pack_artifact,
                source_text=run.source_text,
                source_language=run.source_language,
            )
            _atomic_json(run.pack_json, context_pack_artifact)
            run.retrieval = retrieval
            run.mark("06_CONTEXT_PACK")

    def _load_context_pack(self, run: _PaperRun) -> None:
        """Read back the saved context pack and summarize what it kept and dropped."""
        with run.pack_pickle.open("rb") as stream:
            run.pack = pickle_compat.load(stream)
        if run.retrieval is None and run.pack_json.is_file():
            saved = json.loads(run.pack_json.read_text(encoding="utf-8"))
            run.retrieval = saved.get("summary", {}).get("retrieval")
            run.source_chunks_reason = saved.get("summary", {}).get("source_chunks_reason")
        run.context_pack_summary = {
            "retrieval": run.retrieval,
            "truncated": bool(run.pack.truncated),
            "original_estimated_tokens": int(
                getattr(run.pack, "original_estimated_tokens", 0) or 0
            ),
            "retained_estimated_tokens": int(run.pack.estimated_tokens),
            "token_budget": int(run.pack.token_hard_limit),
            "retained_block_count": len(run.pack.blocks),
            "dropped_evidence_block_count": int(
                getattr(run.pack, "dropped_evidence_block_count", 0) or 0
            ),
            "dropped_reason_counts": deepcopy(
                getattr(run.pack, "dropped_reason_counts", None) or {}
            ),
            "recovery_action": (
                {
                    "zh": "若需要更多证据，请为 Analysis 选择更大上下文的模型后，从 Context Pack 重新执行。",
                    "en": "If more evidence is needed, select an Analysis model with a larger context and rerun from Context Pack.",
                    "ja": "追加の証拠が必要な場合は、より大きなコンテキストを持つ Analysis モデルを選び、Context Pack から再実行してください。",
                }[{"zh": "zh", "ja": "ja"}.get(normalize_source_language(run.source_language), "en")]
                if run.pack.truncated
                else None
            ),
        }
        if run.plan["kind"] == ANALYSIS_FOR_CARD:
            run.context_pack_summary.update(source_chunks_reason=run.source_chunks_reason,
                                            chunk_count=len(run.source_rows))

    def _analyze(self, run: _PaperRun) -> None:
        """07: analyze the context pack, or read back the saved analysis; pass it to the research interaction
        record and recheck its language."""
        analysis_pickle = run.stage_root / "07_analysis.pkl"
        analysis_json = run.stage_root / "07_analysis.json"
        run.analysis_md = run.stage_root / "07_analysis.md"
        if "07_ANALYSIS" not in run.completed:
            run.start("07_ANALYSIS")
            from memorive.research.analysis import analyze

            run.analysis = analyze(
                run.pack,
                run.question,
                data_ownership="self",
                output_language=run.source_language,
                question_origin=run.question_origin,
            )
            valid_ids = {block.source.get("chunk_id") for block in run.pack.blocks}
            emitted_ids = [claim.source_id.get("chunk_id") for claim in run.analysis.literature_support]
            if any(chunk_id not in valid_ids for chunk_id in emitted_ids):
                raise RuntimeError("CORE_ANALYSIS_SOURCE_ID_INVALID")
            rendered_analysis = run.analysis.render(language=run.source_language)
            # The user's question is their own words (any language); the rest of the record is checked.
            checked = replace(run.analysis, question="") if run.question_origin == "user" else run.analysis
            validate_generated_language(
                source_text=run.source_text,
                generated_text=_canonical_bytes(checked).decode("utf-8"),
                source_language=run.source_language,
                artifact_name="Analysis.json",
            )
            validate_generated_language(
                source_text=run.source_text,
                generated_text=rendered_analysis,
                source_language=run.source_language,
                artifact_name="Analysis.md",
            )
            _atomic_pickle(analysis_pickle, run.analysis)
            _atomic_json(analysis_json, run.analysis)
            run.analysis_md.write_text(rendered_analysis, encoding="utf-8")
            run.mark("07_ANALYSIS")
        with analysis_pickle.open("rb") as stream:
            run.analysis = pickle_compat.load(stream)
        # The research interests record the workflow's own analyses as automatic, never as the user's interest; a
        # question the user asked is not one of those.
        if self.interaction_sink is not None and run.question_origin != "user":
            execution_checkpoint()
            # Separate observation receipt; failure never reruns a completed model call.
            try:
                observation=self.interaction_sink(run.context,run.analysis)
            except Exception:
                observation={"status":"OBSERVATION_DELIVERY_FAILED","model_retry_required":False}
            if observation.get("status")!="DISABLED_BY_USER":
                try:
                    _atomic_json(run.stage_root / "research_interaction_receipt.json",observation)
                except OSError:pass  # Observational persistence is not a model failure.
        validate_generated_language(
            source_text=run.source_text,
            generated_text=run.analysis.render(language=run.source_language),
            source_language=run.source_language,
            artifact_name="Analysis checkpoint",
        )

    def _cross_check_judgment(self, run: _PaperRun) -> None:
        """08: check the analysis claims against the source chunks; when the check ran, revise the analysis."""
        run.judgment_json = run.stage_root / "08_judgment.json"
        # An analysis asked of a card completes 08 only with its revision (below). After a stop in between, the
        # check it saved is read back, never asked again.
        saved_check = run.plan["kind"] == ANALYSIS_FOR_CARD and run.judgment_json.is_file()
        if "08_JUDGMENT_CROSS_CHECK" not in run.completed:
            run.start("08_JUDGMENT_CROSS_CHECK")
        if "08_JUDGMENT_CROSS_CHECK" not in run.completed and not saved_check:
            if not run.bridge.node_enabled("08_JUDGMENT_CROSS_CHECK"):
                run.judgment = {
                    "node_id": "08_JUDGMENT_CROSS_CHECK",
                    "execution_status": "SKIPPED",
                    "verification_result": "NOT_ASSESSED",
                    "reason": "DISABLED_BY_WORKFLOW_OR_TASK",
                    "drives_knowledge_admission": False,
                    "trace_total": 0, "trace_resolved": 0,
                    "rulings": [],
                    "deferred": [{"reason": "NODE_DISABLED_HUMAN_REVIEW_REQUIRED"}],
                    "target": {"run_id": run.context.job_id, "paper_id": run.paper_id},
                }
            else:
                from memorive.documents.card_review import verify_research_analysis

                _rows, chunk_texts = self._load_chunks(run.folder, run.paper_id)
                run.judgment = verify_research_analysis(
                    run.analysis,
                    chunk_texts,
                    data_ownership="self",
                    target={
                        "kind": "research_analysis",
                        "run_id": run.context.job_id,
                        "paper_id": run.paper_id,
                        "question": run.question,
                        **({"question_origin": "user"} if run.question_origin == "user" else {}),
                        "analysis_model": run.analysis.analysis_model,
                    },
                    max_gpt=2,
                    candidate_resolver=run.bridge.select_judgment_candidates,
                    output_language=run.source_language,
                )
                run.judgment["independence"] = run.bridge.judgment_independence(run.analysis.analysis_model)
                if run.judgment.get("trace_resolved") != run.judgment.get("trace_total"):
                    raise RuntimeError("Core_JUDGMENT_TRACE_UNRESOLVED")
                if run.judgment.get("drives_knowledge_admission") is not False:
                    raise RuntimeError("Core_JUDGMENT_BOUNDARY_INVALID")
                _validate_judgment_language(
                    run.judgment,
                    source_text=run.source_text,
                    source_language=run.source_language,
                )
            _atomic_json(run.judgment_json, run.judgment)
            # A revision already sent when the app stopped waits for its receipt to be reconciled
            # (ANALYSIS_REVISION_INCOMPLETE_ATTEMPT_...): it is not sent again.
            if run.plan["kind"] != ANALYSIS_FOR_CARD:
                run.mark("08_JUDGMENT_CROSS_CHECK")
        run.judgment = json.loads(run.judgment_json.read_text(encoding="utf-8"))

        if run.judgment.get("execution_status") != "SKIPPED":
            from memorive.documents.workflow.analysis_revision import complete_analysis_revision
            _rows, revision_chunks = self._load_chunks(run.folder, run.paper_id)
            revision_root = run.stage_root / "08_analysis_revision"
            run.analysis, run.judgment = complete_analysis_revision(
                run.analysis, run.pack, run.judgment, revision_chunks, bridge=run.bridge,
                evidence_root=revision_root, output_language=run.source_language,
            )
            if (revision_root / "completed.json").is_file():
                # Original 07/08 artifacts remain immutable; downstream
                # packaging receives the reviewed successor explicitly.
                run.analysis_md = revision_root / "analysis.md"
        if run.plan["kind"] == ANALYSIS_FOR_CARD:
            if run.analysis_md != run.stage_root / "07_analysis.md":
                # The check that goes with the revised analysis is the combined one (first check and the check of
                # the changes); the first check stays in 08_judgment.json.
                run.judgment_json = run.stage_root / "08_final_judgment.json"
                if not run.judgment_json.is_file():
                    _atomic_json(run.judgment_json, run.judgment)
            run.mark("08_JUDGMENT_CROSS_CHECK")

    def _write_human_review(self, run: _PaperRun) -> None:
        """09: write the human review package: of the analysis, or of the card alone for a basic card."""
        run.review_md = run.stage_root / "09_human_review.md"
        if "09_HUMAN_FINAL" not in run.completed:
            run.start("09_HUMAN_FINAL")
            synthetic = "synthetic_one_page_literature_test" in run.context.source_name.casefold()
            if not run.analysis_planned:
                receipt_path = run.stage_root / "04_05_review_admission.json"
                # COMPATIBILITY (兼容): a retry of an earlier build did not carry the receipt; the check is then
                # shown as not recorded.
                receipt = json.loads(receipt_path.read_text(encoding="utf-8")) if receipt_path.is_file() else {}
                review_text = render_card_review(
                    title=run.title, paper_id=run.paper_id, source_sha256=run.context.source_sha256,
                    card_check=receipt.get("card_check") or {}, source_language=run.source_language,
                    synthetic=synthetic)
            else:
                review_text = render_human_review(
                    title=run.title,
                    paper_id=run.paper_id,
                    source_sha256=run.context.source_sha256,
                    question=run.question,
                    analysis=run.analysis,
                    judgment=run.judgment,
                    source_language=run.source_language,
                    synthetic=synthetic,
                )
            validate_generated_language(
                source_text=run.source_text,
                generated_text=review_text,
                source_language=run.source_language,
                artifact_name="HumanReview.md",
            )
            run.review_md.write_text(review_text, encoding="utf-8")

    @staticmethod
    def _drop_working_original(run: _PaperRun) -> None:
        """The working copy's [PDF] of a paper whose original stays in Zotero or Obsidian: the text, the chunks and the
        card are memo's, the PDF is not (the worker lets the inbox's copy go once the job has succeeded)."""
        for path in list(run.folder.iterdir()):
            if path.is_file() and (path.name.startswith("[PDF]") or path.name.startswith("[Original]")):
                remove_file(path)

    def _list_card_analysis_products(self, run: _PaperRun) -> None:
        """The products of an analysis asked of a card: its context pack, the analysis (the revised one when 08
        revised it), the check that goes with it and the human review of that analysis. The card, the chunks and
        the original stay the card task's."""
        run.source_document_text = run.source_text
        run.artifact_specs = (*self._analysis_product_specs(run), self._human_review_spec(run))

    def _list_products(self, run: _PaperRun) -> None:
        """Find the paper's files and list every product: id, kind, source file, library path and display name."""
        source_documents = [
            path
            for path in run.folder.iterdir()
            if path.is_file()
            and (path.name.startswith("[PDF]") or path.name.startswith("[Original]"))
        ]
        held = run.context.held_elsewhere
        if len(source_documents) != 1 and not (held and not source_documents):
            raise RuntimeError(
                f"CORE_SOURCE_DOCUMENT_CARDINALITY:{len(source_documents)}"
            )
        source_document = source_documents[0] if source_documents else None
        raw = self._one(run.folder, "[RawMD]", ".md")
        clean = self._one(run.folder, "[CleanMD]", ".md")
        chunks = self._one(run.folder, "[Chunks]", ".jsonl")
        run.source_document_text = raw.read_text(encoding="utf-8")
        managed_folder = document_folder(
            run.context.artifact_root,
            paper_id=run.paper_id,
            title=run.title,
        )
        # An original held in Zotero or Obsidian has no product: the products keep no copy of it.
        original_spec = () if held else ((
            "core-source-document",
            "CORE_SOURCE_DOCUMENT",
            source_document,
            managed_folder / source_document.name,
            "原始文献",
        ),)
        run.artifact_specs = original_spec + (
            (
                "core-raw-document",
                "CORE_RAW_DOCUMENT",
                raw,
                document_artifact_path(
                    run.context.artifact_root,
                    artifact_kind="RawMD",
                    paper_id=run.paper_id,
                    title=run.title,
                ),
                "原始转换文档",
            ),
            (
                "core-clean-document",
                "CORE_CLEAN_DOCUMENT",
                clean,
                document_artifact_path(
                    run.context.artifact_root,
                    artifact_kind="CleanMD",
                    paper_id=run.paper_id,
                    title=run.title,
                ),
                "清洗文档",
            ),
            (
                "core-chunks",
                "CORE_CHUNKS",
                chunks,
                document_artifact_path(
                    run.context.artifact_root,
                    artifact_kind="Chunks",
                    paper_id=run.paper_id,
                    title=run.title,
                ),
                "Chunks",
            ),
            (
                "core-card",
                "CORE_CARD",
                run.card_path,
                document_artifact_path(
                    run.context.artifact_root,
                    artifact_kind="Card",
                    paper_id=run.paper_id,
                    title=run.title,
                ),
                "Card",
            ),
        )
        if run.analysis_planned:
            run.artifact_specs += self._analysis_product_specs(run)
        run.artifact_specs += (self._human_review_spec(run),)
        # Page structure candidates keep their own source-bound bundle.
        structure_root=run.context.run_root/'structure-candidate'
        if (structure_root/'bundle.json').is_file():
            from memorive.documents.processing.document_structure.bundle import publication_specs
            run.artifact_specs += publication_specs(structure_root,managed_folder/'structure')

    @staticmethod
    def _human_review_spec(run: _PaperRun) -> tuple:
        """The product of 09, which every plan has."""
        return (
            "core-human-review",
            "CORE_HUMAN_REVIEW",
            run.review_md,
            document_artifact_path(
                run.context.artifact_root,
                artifact_kind="HumanReview",
                paper_id=run.paper_id,
                title=run.title,
            ),
            "人工最终复核包",
        )

    @staticmethod
    def _analysis_product_specs(run: _PaperRun) -> tuple:
        """The products of the analysis part of a task (06 to 08)."""
        return (
            (
                "core-context-pack",
                "CORE_CONTEXT_PACK",
                run.pack_json,
                document_artifact_path(
                    run.context.artifact_root,
                    artifact_kind="ContextPack",
                    paper_id=run.paper_id,
                    title=run.title,
                ),
                "Context Pack",
            ),
            (
                "core-analysis",
                "CORE_ANALYSIS",
                run.analysis_md,
                document_artifact_path(
                    run.context.artifact_root,
                    artifact_kind="Analysis",
                    paper_id=run.paper_id,
                    title=run.title,
                ),
                "Analysis",
            ),
            (
                "core-judgment-review",
                "CORE_JUDGMENT_REVIEW",
                run.judgment_json,
                document_artifact_path(
                    run.context.artifact_root,
                    artifact_kind="Judgment",
                    paper_id=run.paper_id,
                    title=run.title,
                ),
                "判断类异源校对",
            ),
        )

    def _deliver(self, run: _PaperRun) -> None:
        """List and copy the products into the library. A failure here is a delivery failure (the worker records
        failure_stage 'delivery'): the steps of the plan are done, and a retry starts from the admitted card."""
        try:
            if run.plan["kind"] == ANALYSIS_FOR_CARD:
                self._list_card_analysis_products(run)
            else:
                self._list_products(run)
            self._copy_products(run)
            if run.context.held_elsewhere:
                self._drop_working_original(run)
        except Exception as error:
            error.failure_stage = "delivery"
            raise

    def _copy_products(self, run: _PaperRun) -> None:
        """Recheck the language of each text product, copy the products into the library, write the folder
        manifest and make the artifact records."""
        # The source-language rule is checked again just before each text product enters the library. RawMD is
        # the source itself; later text must not add Han that is not in it.
        for (
            _artifact_id,
            artifact_kind,
            source_path,
            _target_path,
            _display_name,
        ) in run.artifact_specs:
            if artifact_kind in {"CORE_SOURCE_DOCUMENT","CORE_STRUCTURE_CANDIDATE"}:
                continue
            _validate_artifact_language(
                source_path,
                artifact_kind=artifact_kind,
                source_text=run.source_document_text,
                source_language=run.source_language,
            )
        copied_artifacts = [
            (
                artifact_id,
                artifact_kind,
                self._copy(source_path, target_path, original=artifact_kind == "CORE_SOURCE_DOCUMENT"),
                display_name,
            )
            for artifact_id, artifact_kind, source_path, target_path, display_name
            in run.artifact_specs
        ]
        if run.plan["kind"] == ANALYSIS_FOR_CARD:
            # No folder manifest: the paper's folder is the card task's; this task's record is its
            # worker_result.json (analysis_versions), which names the card it was made from.
            run.artifacts = tuple(self._artifact(artifact_id=artifact_id, kind=artifact_kind, path=target_path,
                                                 display_name=display_name)
                                  for artifact_id, artifact_kind, target_path, display_name in copied_artifacts)
            return
        manifest_path = document_artifact_path(
            run.context.artifact_root,
            artifact_kind="FolderManifest",
            paper_id=run.paper_id,
            title=run.title,
        )
        _atomic_json(
            manifest_path,
            {
                # v2 (DATA_FILES.md, "Paper folders"): v1 and the paper's identity, where its original is,
                # and which job wrote each file.
                "schema_version": "DesktopDocumentFolderManifest-v2",
                "unit_id": run.paper_id,
                "unit_kind": "paper",
                "source": _source_record(run.context.held_elsewhere),
                "folder_policy": {
                    "schema_version": self.folder_management_policy.payload[
                        "schema_version"
                    ],
                    "revision": self.folder_management_policy.payload["revision"],
                    "sha256": self.folder_management_policy.sha256,
                },
                "job_id": run.context.job_id,
                "paper_id": run.paper_id,
                "title": run.title,
                "layout": "ONE_PAPER_ONE_FOLDER_FLAT",
                "files": [
                    {
                        "artifact_id": artifact_id,
                        "kind": artifact_kind,
                        "name": target_path.name,
                        "sha256": _sha256_file(target_path),
                        "bytes": target_path.stat().st_size,
                        "made_by": {"job": run.context.job_id},
                    }
                    for artifact_id, artifact_kind, target_path, _display_name
                    in copied_artifacts
                    if artifact_kind != "CORE_STRUCTURE_CANDIDATE"
                ],
                "legacy_files_deleted": 0,
                "settings_files_touched": 0,
            },
        )
        copied_artifacts.append(
            (
                "core-folder-manifest",
                "CORE_FOLDER_MANIFEST",
                manifest_path,
                "文件夹清单",
            )
        )
        run.artifacts = tuple(
            self._artifact(
                artifact_id=artifact_id,
                kind=artifact_kind,
                path=target_path,
                display_name=display_name,
            )
            for artifact_id, artifact_kind, target_path, display_name
            in copied_artifacts
        )

    def _delivery_record(self, run: _PaperRun) -> dict[str, Any]:
        """What this task delivered, kept in the worker result: its plan, how the checks ran, the exact card and
        the analysis made from it (none for a basic card)."""
        products = {artifact.artifact_id: artifact for artifact in run.artifacts}
        if run.plan["kind"] == ANALYSIS_FOR_CARD:
            return self._card_analysis_record(run, products)
        card_ref = {"source_sha256": run.context.source_sha256, "job_id": run.context.job_id,
                    "artifact_id": "core-card", "sha256": products["core-card"].sha256}
        receipt = run.stage_root / "04_05_review_admission.json"
        # COMPATIBILITY (兼容): admission receipts written before v2.10 do not say how 04 ran.
        card_check = (json.loads(receipt.read_text(encoding="utf-8")).get("card_check")
                      if receipt.is_file() else None)
        checks = {"04_CARD_CROSS_CHECK": card_check or {"outcome": "NOT_RECORDED"}}
        analysis_versions = []
        if run.analysis_planned:
            overrides = (self.task_control_store.overrides(run.context.job_id)
                         if self.task_control_store is not None else {})
            checks["08_JUDGMENT_CROSS_CHECK"] = {
                "outcome": "SKIPPED_BY_USER" if run.judgment.get("execution_status") == "SKIPPED" else "CHECKED",
                "chosen_in": "TASK" if "enabled" in overrides.get("08_JUDGMENT_CROSS_CHECK", {}) else "WORKFLOW"}
            analysis_versions.append({"job_id": run.context.job_id, "artifact_id": "core-analysis",
                                      "sha256": products["core-analysis"].sha256, "based_on_card": card_ref})
        return {"plan_version": run.plan["version"], "plan_kind": run.plan["kind"], "checks": checks,
                "card_ref": card_ref, "analysis_versions": analysis_versions}

    def _card_analysis_record(self, run: _PaperRun, products: Mapping[str, CoreArtifact]) -> dict[str, Any]:
        """The delivery record of an analysis asked of a card: card_ref is the card it was made from (another
        task's), and its one analysis version says what was asked, what was read and how 08 ran."""
        from memorive.documents.workflow import card_analysis
        overrides = (self.task_control_store.overrides(run.context.job_id)
                     if self.task_control_store is not None else {})
        check = {"outcome": "SKIPPED_BY_USER" if run.judgment.get("execution_status") == "SKIPPED" else "CHECKED",
                 "chosen_in": "TASK" if "enabled" in overrides.get("08_JUDGMENT_CROSS_CHECK", {}) else "WORKFLOW"}
        if (run.stage_root / "08_analysis_revision" / "completed.json").is_file():
            check["revised"] = True
        asked = run.context.card_analysis
        scope = card_analysis.source_scope(run.pack, run.context_pack_summary, asked, run.judgment)
        version = card_analysis.version_record(job_id=run.context.job_id, frozen=asked, products=products,
                                               check=check, output_language=run.source_language, scope=scope)
        return {"plan_version": run.plan["version"], "plan_kind": run.plan["kind"],
                "checks": {"08_JUDGMENT_CROSS_CHECK": check}, "card_ref": dict(asked["card_ref"]),
                "analysis_versions": [version]}

    def _finish_paper(self, run: _PaperRun) -> Any:
        """Write the run summary, mark the plan's last step done and return the products and metrics."""
        context_node = run.bridge.nodes.get("06_CONTEXT_PACK") or {}
        metrics = {
            "paper_id": run.paper_id,
            "question": run.question,
            "source_language": run.source_language,
            "source_language_evidence": run.source_language_evidence,
            "core_modules_reused": ["M01", "M02", "M03", "M04", "M06", "M08", "M09", "RUNTIME_LOG"],
            "capabilities_successors_reused": ["LONG_DOCUMENT_SEGMENTED_DISTILLATION"],
            "folder_management_policy": {
                "schema_version": self.folder_management_policy.payload[
                    "schema_version"
                ],
                "revision": self.folder_management_policy.payload["revision"],
                "sha256": self.folder_management_policy.sha256,
            },
            "long_document_distill": run.capabilities_distill_metrics,
            "embedding_enabled": run.embedding["enabled"],
            "embedding_profile_ref": run.embedding.get("profile_ref") if run.embedding["enabled"] else None,
            "context_profile_source_node_id": (context_node.get("profile_source_node_id")
                                               if run.analysis_planned else None),
            "context_pack": run.context_pack_summary,
            "model_accounting": run.bridge.metrics(),
            "human_final_state": ("REVIEW_PACKAGE_READY_NO_AUTOMATED_SCIENTIFIC_VERDICT" if run.analysis_planned
                                  else "CARD_REVIEW_PACKAGE_READY_NO_ANALYSIS_PLANNED"),
            **self._delivery_record(run),
        }
        _atomic_json(run.context.run_root / "core_execution_summary.json", metrics)
        if "09_HUMAN_FINAL" in run.node_ids and "09_HUMAN_FINAL" not in run.completed:
            run.mark("09_HUMAN_FINAL")
        return CoreExecutionResult(artifacts=run.artifacts, metrics=metrics)


__all__ = ["CorePipelineExecutor"]
