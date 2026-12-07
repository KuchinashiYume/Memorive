"""An analysis asked of a delivered card (plan analysis_for_card, documents/workflow/card_analysis.py) through the
actual inbox, worker and executor, offline; only the model runner is replaced (the counting runner of
test_optional_embedding_flow, which also records what the analysis model was sent). A subprocess owns the
document engine's roots.

- main: a basic card is delivered with analysis off in the settings; a Chinese question about the English paper
  becomes a task of its own that runs 06 to 08 only, delivers its own three files and names the card it was made
  from; the card's task, its files and its bindings do not change. The request is replayed by its key, refused
  with the same key and another question.
- what the analysis read: the blocks named in the version record are the blocks sent to the analysis model.
- two requests with the same question: two tasks, two versions.
- not ready: no analysis model, or its key missing: nothing is queued and nothing is called; a card model without a
  key does not count.
- refused requests, and a card file gone between the request and the run.
- a request whose inbox item or intent cannot be read, or whose card task's store fails, stops with that error;
  nothing is looked up, queued or written over.
- stops at four places deliver once; a stop between the revision's send and its receipt is not sent again.
- 08 revises the analysis: the revised analysis and the combined check are delivered.
- a failed 07 retried from the task page; a Chinese sentence the model adds to the English analysis still fails.
- vectors: used when the card's task embedded with today's embedding and the store holds these chunks; otherwise
  the chunks alone, with the reason.
- the library: an analysis task whose files are gone never takes the paper row; a card task whose products are gone
  leaves the analysis task's own files shown under the paper.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from types import SimpleNamespace

import pytest

DESKTOP = Path(__file__).resolve().parents[1]
ANALYSIS_IDS = ["06_CONTEXT_PACK", "07_ANALYSIS", "08_JUDGMENT_CROSS_CHECK", "09_HUMAN_FINAL"]
QUESTION = "只比较测试条件，说明钟表结果能否直接对照"
HAN = re.compile(r"[㐀-䶿一-鿿]")


def ok(reply, model):
    return dict(status="PASS", response=reply, returned_model=model["model_name"],
                execution_receipt=dict(status="PASS", behavior_sha256="A" * 64,
                                       token_usage={"prompt_tokens": 10, "completion_tokens": 10,
                                                    "total_tokens": 20}))


def make_models(mode, **options):
    from test_optional_embedding_flow import Models

    class AnalysisModels(Models):
        """Models of test_optional_embedding_flow, which also keeps the analysis prompts; options: dispute (the
        first judgment disputes the first claim; 08 revises it), fail_analysis_once, han (Chinese text added to the
        analysis)."""

        def __init__(self):
            super().__init__(mode)
            self.prompts, self.judgments = [], 0
            self.options = options

        def execute_structured_chat(self, *, prompt, response_schema, model, **args):
            props = response_schema.get("properties", {})
            if "repairs" in props:
                self.calls.append("revision")
                return ok({"repairs": [{"index": 0, "source_chunk_id": self.result_id,
                                        "text": "The clock gained 2 minutes in the week it was observed."}]}, model)
            if "literature_support" in props:
                self.prompts.append(prompt)
                if self.options.get("fail_analysis_once") and "analysis" not in self.calls:
                    self.calls.append("analysis")
                    return {"status": "FAILED", "reason": "TEST_CHAT_UNAVAILABLE"}
                if self.options.get("han"):
                    self.calls.append("analysis")
                    return ok({"literature_support": [{"text": "The clock gained 2 minutes under 测试条件.",
                                                       "source_chunk_id": self.result_id}],
                               "possibly_irrelevant": [], "ai_general_knowledge": [], "risks_and_uncertainties": [],
                               "recheck_locations": []}, model)
            if "agrees" in props:
                self.judgments += 1
                if self.options.get("dispute") and self.judgments == 1:
                    self.calls.append("judgment")
                    return ok({"agrees": False, "disputes": [
                        {"type": "overstatement", "detail": "The source says the clock gained 2 minutes over a week.",
                         "quote": "The clock gained 2 minutes."}]},
                        model)
            return super().execute_structured_chat(prompt=prompt, response_schema=response_schema, model=model, **args)

    return AnalysisModels()


def setup(root, *, embedding=False, analysis_on=False, **options):
    sys.path[:0] = [str(DESKTOP / folder) for folder in ("source", "tests", "examples", "product/desktop", ".")]
    import document_processing as pdf
    from test_workflow_embedding_split import _add_api_model, _node
    from memorive.desktop.current_task import CurrentTaskProductController
    from memorive.desktop.current_task.workflow_mapping import build_core_execution_snapshot
    from memorive.desktop.service.adapters import RealFacadeAdapter
    from memorive.desktop.service.composite_adapter import CompositeServiceAdapter
    from memorive.desktop.service.control_store import ControlStore
    from memorive.desktop.settings.contracts import default_settings
    from memorive.desktop.service.facade import ApplicationFacade
    from memorive.documents.data_review.service import ReviewService
    from memorive.documents.inbox import InboxController
    from memorive.documents.inbox.service_adapter import InboxServiceAdapter
    from memorive.documents.workflow.executor import CorePipelineExecutor
    from memorive.documents.workflow.worker import CoreVerticalWorker
    from memorive.documents.workflow.task_controls import TaskControlStore
    from memorive.platform.jobs.sandbox_store import SandboxJobStore

    root.mkdir(exist_ok=True, parents=True)
    source = root / "source"
    source.mkdir()
    pdf.PARAGRAPHS = ["Accuracy of a station clock", "Introduction. We asked how the station clock changed over a week.",
                      "Methods. We compared the clock to a time signal every afternoon for one week.",
                      "Results. The clock gained 2 minutes.", "Conclusion. The clock ran fast during the observation.",
                      "Limitations. Only one clock was tested and the study lasted one week."]
    paper = source / "Clock.pdf"
    pdf.write_pdf(paper)
    settings = default_settings()
    assert _node(settings, "analysis")["enabled"] is False   # a new install: the base card only
    _node(settings, "analysis")["enabled"] = analysis_on
    _add_api_model(settings, config_id="deepseek", model_name="deepseek-v4-pro")
    _add_api_model(settings, config_id="openai", model_name="gpt-5.4")
    for key in ("card_distill", "analysis"):
        _node(settings, key)["profile_ref"] = "deepseek"
    for key in ("transport_review", "judgment_review"):
        _node(settings, key)["profile_ref"] = "openai"
    _node(settings, "ingest")["fallback_profile_ref"] = "openai"
    if embedding:
        _add_api_model(settings, config_id="embed", model_name="bge-m3")
        _add_api_model(settings, config_id="embed2", model_name="bge-m3")
        _node(settings, "chunk_embedding").update(enabled=True, profile_ref="embed")
    models = make_models("on" if embedding else "off", **options)
    facade = ApplicationFacade(SandboxJobStore(root / "jobs", owner_id="analysis-test"))
    inbox = InboxController(source_roots=[source], data_root=root / "inbox", include_sample_projection=False)
    controls = TaskControlStore(root / "task")
    executor = CorePipelineExecutor(validation_runner=models, runtime_root=root / "runtime", task_control_store=controls)
    models.runtime = executor

    def snapshot(plan=None):
        return build_core_execution_snapshot(settings, settings_revision=1, plan=plan,
                                             document_structure_config=worker.review_service.structure.snapshot())

    inbox.workflow_snapshot_provider = snapshot
    # As the desktop service wires it (service_main.py).
    from memorive.documents.workflow import card_analysis
    inbox.card_analysis_requester = lambda **request: card_analysis.request(inbox, facade, worker.places, snapshot,
                                                                            **request)
    inbox.card_analysis_readiness_provider = lambda: card_analysis.readiness(snapshot)
    worker = CoreVerticalWorker(facade=facade, inbox=inbox, profile_root=root / "profile",
                                workflow_snapshot_provider=snapshot, executor=executor, task_control_store=controls)
    worker.review_service = executor.review_service = ReviewService(worker, models)
    from memorive.documents.workflow.outcome import job_outcome
    inbox.task_outcome_provider = lambda job_id, *, look_for_files=False: job_outcome(
        facade.get_job(job_id), worker.places, overrides=controls.overrides(job_id), look_for_files=look_for_files)
    service = CompositeServiceAdapter(RealFacadeAdapter(facade), None, InboxServiceAdapter(inbox))
    tasks = CurrentTaskProductController(service, ControlStore(root / "control"), DESKTOP / "contracts/verification",
                                         core_task_control_root=root / "task", job_places=worker.places,
                                         task_lifecycle_root=root / "tasks")
    started = []
    mark_started = controls.mark_started

    def record_start(job_id, node_id, **kwargs):
        if "pause_callback" in kwargs:   # only the executor passes one: the steps that actually ran
            started.append((job_id, node_id))
        return mark_started(job_id, node_id, **kwargs)

    controls.mark_started = record_start
    inbox.set_auto_run(True)
    assert inbox.import_paths([paper], request_id="paper")["auto_dispatch"]
    card = worker.run_pending_once()
    plan = "card_with_analysis" if analysis_on else "base_card"
    assert card["status"] == "SUCCEEDED" and card["metrics"]["plan_kind"] == plan, card
    assert ("analysis" in models.calls) is analysis_on
    bindings = {b["artifact_id"]: b for b in facade.get_job(card["job_id"])["artifact_bindings"]}
    card_ref = card["metrics"]["card_ref"]
    source_ref = {"job_id": card["job_id"], "source_sha256": card_ref["source_sha256"],
                  "chunks_ref": {"artifact_id": "core-chunks", "sha256": bindings["core-chunks"]["sha256"]}}
    return SimpleNamespace(root=root, models=models, facade=facade, inbox=inbox, executor=executor, worker=worker,
                           tasks=tasks, service=service, settings=settings, snapshot=snapshot, started=started, card=card,
                           card_ref=card_ref, source_ref=source_ref, node=lambda key: _node(settings, key),
                           add_model=lambda **kw: _add_api_model(settings, **kw))


def ask(w, key, question=QUESTION, *, card_ref=None, source_ref=None):
    from memorive.documents.workflow import card_analysis
    return card_analysis.request(w.inbox, w.facade, w.worker.places, w.snapshot, request_key=key,
                                 card_ref=card_ref or w.card_ref, source_ref=source_ref or w.source_ref,
                                 user_question=question)


def refused(code, call):
    from memorive.documents.workflow.card_analysis import CardAnalysisRefused
    with pytest.raises(CardAnalysisRefused) as caught:
        call()
    assert str(caught.value) == code, caught.value


def stop_once(owner, name, *, at=1, error=None):
    """The app stops (or, with error, the step fails) at the at-th call of owner.name, once."""
    from memorive.documents.workflow.worker import CoreWorkerInterrupted
    original = getattr(owner, name)
    calls = [0]

    def wrapper(*args, **kwargs):
        calls[0] += 1
        if calls[0] == at:
            raise error or CoreWorkerInterrupted("stopped at " + name)
        return original(*args, **kwargs)

    setattr(owner, name, wrapper)


def run_to_end(w):
    from memorive.documents.workflow.worker import CoreWorkerInterrupted
    stops = 0
    while True:
        try:
            return w.worker.run_pending_once(), stops
        except CoreWorkerInterrupted:
            stops += 1


def core_bindings(w, job_id):
    rows = [b for b in w.facade.get_job(job_id).get("artifact_bindings", []) if b["artifact_id"].startswith("core-")]
    assert len(rows) == len({b["artifact_id"] for b in rows}), rows
    return {b["artifact_id"]: b for b in rows}


def product(w, job_id, artifact_id):
    binding = core_bindings(w, job_id)[artifact_id]
    path = w.worker.places.product_file(job_id, binding["locator"])
    data = path.read_bytes()
    assert hashlib.sha256(data).hexdigest().upper() == binding["sha256"].upper()
    return data


def card_task_state(w):
    """The card task as it is on record and on disk: its job, its bindings and every product file's bytes."""
    job_id = w.card["job_id"]
    job = w.facade.get_job(job_id)
    products = w.worker.places.products(job_id)
    files = {str(path.relative_to(products)): hashlib.sha256(path.read_bytes()).hexdigest()
             for path in sorted(products.rglob("*")) if path.is_file()}
    return job["version"], json.dumps(job["artifact_bindings"], sort_keys=True), files


def check_delivered(w, receipt, *, question=QUESTION, judged=1, retrieval="SOURCE_CHUNKS", reason="EMBEDDING_OFF"):
    from memorive.documents.workflow.outcome import job_outcome
    assert receipt["status"] == "SUCCEEDED", receipt
    job_id = receipt["job_id"]
    assert job_id != w.card["job_id"]
    bindings = core_bindings(w, job_id)
    assert set(bindings) == {"core-context-pack", "core-analysis", "core-judgment-review", "core-human-review"}, bindings
    metrics = receipt["metrics"]
    assert (metrics["plan_version"], metrics["plan_kind"]) == (2, "analysis_for_card")
    assert metrics["card_ref"] == w.card_ref
    version, = metrics["analysis_versions"]
    assert version["job_id"] == job_id and version["based_on_card"] == w.card_ref
    assert version["sha256"] == bindings["core-analysis"]["sha256"].upper()
    assert version["context_ref"]["sha256"] == bindings["core-context-pack"]["sha256"].upper()
    assert version["judgment_ref"]["sha256"] == bindings["core-judgment-review"]["sha256"].upper()
    assert version["human_review_ref"]["sha256"] == bindings["core-human-review"]["sha256"].upper()
    assert (version["user_question"], version["question_origin"], version["output_language"]) == (question, "user", "en")
    scope = version["source_scope"]
    assert scope["source_ref"] == w.source_ref and scope["basis"] == "SAVED_CHUNKS"
    assert (scope["retrieval"], scope["source_chunks_reason"]) == (retrieval, reason), scope
    # What it read is what the analysis model was sent: every block named, and the question word for word.
    prompt = w.models.prompts[-1]
    assert question in prompt and scope["sent_blocks"]
    chunks = {json.loads(line)["chunk_id"]: json.loads(line)["text"]
              for line in product(w, w.card["job_id"], "core-chunks").decode("utf-8").splitlines() if line}
    for block in scope["sent_blocks"]:
        assert block["chunk_id"] in prompt and set(block["member_chunk_ids"]) <= chunks.keys(), block
    assert len(scope["checked_chunk_ids"]) == judged and set(scope["checked_chunk_ids"]) <= chunks.keys()
    analysis = product(w, job_id, "core-analysis").decode("utf-8")
    assert analysis.startswith("Custom analysis") and not HAN.search(analysis), analysis
    # The review package of this analysis: the analysis in it, the question not copied in.
    review = product(w, job_id, "core-human-review").decode("utf-8")
    assert "Custom analysis" in review and not HAN.search(review), review
    assert w.tasks.projector.project(job_id)["graph"]["workflow_nodes"][0]["node_id"] == "06_CONTEXT_PACK"
    assert [n["node_id"] for n in w.tasks.projector.project(job_id)["graph"]["workflow_nodes"]] == ANALYSIS_IDS
    outcome = job_outcome(w.facade.get_job(job_id), w.worker.places)
    assert outcome["plan"] == {"version": 2, "kind": "analysis_for_card"} and outcome["missing_products"] == []
    return version


def library_of(w):
    """The library page's controller over the real jobs (as test_processing_plan_flow builds it)."""
    from memorive.documents.library.core_products import CoreProducts
    from memorive.documents.library.product_controller import LibraryProductController
    from memorive.desktop.api.inbox_files import InboxFilesMixin
    from memorive.desktop.service.adapters import RealFacadeAdapter
    from memorive.desktop.service.composite_adapter import CompositeServiceAdapter
    from memorive.desktop.service.control_store import ControlStore
    from memorive.documents.inbox.service_adapter import InboxServiceAdapter
    from memorive.platform.folders.policy import ProfileFolderManager
    from memorive.platform.json_files import write_json_atomic
    service = CompositeServiceAdapter(RealFacadeAdapter(w.facade), None, InboxServiceAdapter(w.inbox))
    products = CoreProducts(service=service, profile_path=ProfileFolderManager(w.root / "profile").path_for,
                            state_dir=w.root / "state", write_json_file=write_json_atomic,
                            is_reparse_point=InboxFilesMixin._is_reparse_point)
    library = LibraryProductController(service, ControlStore(w.root / "control"), DESKTOP / "contracts/integration",
                                       DESKTOP / "fixtures_integration", w.root / "state/library",
                                       include_synthetic_projection=False, core_artifact_provider=products.rows)
    library.core_artifacts()
    return library


def paper_of(library, job_id):
    """The paper row's id and the ids of its card and analysis files."""
    children = {entry["source_artifact_id"]: key for key, entry in library.core_entries_by_artifact_id.items()
                if entry["job_id"] == job_id and key in library.core_row_aliases}
    paper, = {library.core_row_aliases[key] for key in children.values()}
    return paper, children


def review_base_card(root):
    """A basic card is confirmed once the card is opened; there is no analysis to look for."""
    w = setup(root)
    library = library_of(w)
    paper, children = paper_of(library, w.card["job_id"])
    review = library.paper_review
    shown = library.get_artifact(paper)
    assert (shown["review_required"], shown["review_missing"], shown["review_confirmed"]) == (["core-card"], [], False)
    refused_confirm(review, paper, "PAPER_REVIEW_OPEN_CURRENT_CARD_REQUIRED")
    review.open(children["core-chunks"])   # opening another file of the run is not reading the card
    assert not review.metadata(paper)["review_opened"]
    review.open(children["core-card"])
    # The card goes after the list was made: the confirmation looks at the disk, not at the list.
    card = Path(library.core_entries_by_artifact_id[children["core-card"]]["private_path"])
    kept = card.read_bytes()
    card.unlink()
    refused_confirm(review, paper, "PAPER_REVIEW_REQUIRED_FILE_MISSING:core-card")
    card.write_bytes(kept)
    receipt = review.confirm(paper)
    assert receipt["status"] == "PASS" and receipt["review"]["review_confirmed"]
    assert library.get_artifact(paper)["status"] == "复核通过"
    from memorive.documents.library.paper_review import PaperReview
    assert PaperReview(library).metadata(paper)["review_confirmed"]


def review_full_plan(root):
    """The full plan still needs the card and the analysis; with its analysis gone it is not confirmed as a basic
    card, and says which file is missing."""
    w = setup(root, analysis_on=True)
    library = library_of(w)
    paper, children = paper_of(library, w.card["job_id"])
    review = library.paper_review
    assert library.get_artifact(paper)["review_required"] == ["core-card", "core-analysis"]
    review.open(children["core-card"])
    refused_confirm(review, paper, "PAPER_REVIEW_OPEN_CURRENT_CARD_AND_ANALYSIS_REQUIRED")
    analysis = core_bindings(w, w.card["job_id"])["core-analysis"]
    w.worker.places.product_file(w.card["job_id"], analysis["locator"]).unlink()
    library = library_of(w)
    review = library.paper_review
    shown = library.get_artifact(paper)
    assert shown["review_missing"] == ["core-analysis"] and not shown["review_confirmed"], shown
    refused_confirm(review, paper, "PAPER_REVIEW_REQUIRED_FILE_MISSING:core-analysis")
    # Every product gone: the task is one unavailable row without a plan record; nothing is required or missing
    # that the library could know, and it is not confirmed.
    products = w.worker.places.products(w.card["job_id"])
    for path in [path for path in products.rglob("*") if path.is_file()]:
        os.chmod(path, 0o600)   # the original is kept read-only
        path.unlink()
    library = library_of(w)
    gone, = {library.core_row_aliases[key] for key, entry in library.core_entries_by_artifact_id.items()
             if entry["job_id"] == w.card["job_id"] and key in library.core_row_aliases}
    shown = library.get_artifact(gone)
    assert (shown["review_required"], shown["review_missing"], shown["review_confirmed"]) == (None, None, False), shown
    refused_confirm(library.paper_review, gone, "PAPER_REVIEW_FILES_UNAVAILABLE")


def hung_under_the_paper(root):
    """Analyses asked through the inbox hang under the paper whose card was confirmed: the paper row still shows the
    card's task and its confirmation; each analysis is reviewed on its own, the same text twice is two versions."""
    w = setup(root)
    library = library_of(w)
    paper, children = paper_of(library, w.card["job_id"])
    library.paper_review.open(children["core-card"])
    library.paper_review.confirm(paper)
    before = library.get_artifact(paper)
    receipt_file = library.paper_review.path.read_bytes()
    # The window asks with what the paper's row names: the card it shows and that task's chunks.
    refs = before["card_analysis_refs"]
    assert refs == {"card_ref": w.card_ref, "source_ref": w.source_ref}, refs
    first = w.inbox.request_card_analysis(request_id="q1", user_question=QUESTION, **refs)
    assert first["status"] == "QUEUED" and w.inbox.card_analysis_readiness()["ready"]
    check_delivered(w, w.worker.run_pending_once())
    library = library_of(w)
    review = library.paper_review
    shown = library.get_artifact(paper)
    # The analysis never takes the paper's place: a next question still names the card task.
    assert shown["card_analysis_refs"] == refs
    assert (shown["task"], shown["review_confirmed"]) == (w.card["job_id"], True), shown
    assert shown["review_manifest_sha256"] == before["review_manifest_sha256"]
    assert shown["source_file_name"] == before["source_file_name"]
    version, = shown["asked_analyses"]
    assert version["based_on_current_card"] and version["user_question"] == QUESTION
    assert version["based_on_card"] == w.card_ref and version["version"]["user_question"] == QUESTION
    # Its own review package (09, with the analysis), not the card task's.
    review_job = library.core_entries_by_artifact_id[version["human_review_artifact_id"]]["job_id"]
    assert review_job == version["job_id"] != w.card["job_id"]
    assert shown["analysis_reviews"] == {"total": 1, "confirmed": 0, "pending": 1, "missing": 0}
    analysis_id = version["artifact_id"]
    own = library.get_artifact(analysis_id)
    assert (own["job_id"], own["review_opened"], own["status"]) == (version["job_id"], False, "待人工复核"), own
    assert own["card_analysis"]["user_question"] == QUESTION and own["review_required"] == ["core-analysis"]
    refused_confirm(review, analysis_id, "PAPER_REVIEW_OPEN_ANALYSIS_REQUIRED")
    review.open(analysis_id)
    with pytest.raises(ValueError, match="PAPER_REVIEW_VERSION_CHANGED"):
        library.call("library.confirm_core_review", {"artifact_id": analysis_id, "expected_sha256": "0" * 64})
    receipt = library.call("library.confirm_core_review", {"artifact_id": analysis_id,
                                                           "expected_sha256": own["review_version_sha256"]})
    assert receipt["status"] == "PASS" and receipt["review"]["review_confirmed"]
    # The paper's receipt is the card's as before; the analysis's is its own.
    state = json.loads(library.paper_review.path.read_text(encoding="utf-8"))
    assert state["versions"] == json.loads(receipt_file)["versions"] and len(state["subjects"]) == 1
    # The same question again: another task and another version, which is not confirmed by the first.
    w.inbox.request_card_analysis(request_id="q2", card_ref=w.card_ref, source_ref=w.source_ref,
                                  user_question=QUESTION)
    check_delivered(w, w.worker.run_pending_once())
    library = library_of(w)
    shown = library.get_artifact(paper)
    assert [v["review"]["review_confirmed"] for v in shown["asked_analyses"]] == [True, False]
    assert shown["analysis_reviews"] == {"total": 2, "confirmed": 1, "pending": 1, "missing": 0}
    assert shown["review_confirmed"] and shown["task"] == w.card["job_id"]
    # The inbox follows each request to its task.
    detail = w.inbox.item_detail(first["item_id"])
    assert (detail["user_question"], detail["card_ref"], detail["preview_mode"]) == (QUESTION, w.card_ref, "NONE")
    assert detail["outcome"]["plan"] == {"version": 2, "kind": "analysis_for_card"}


def delete_products(w, job_id):
    for path in [path for path in w.worker.places.products(job_id).rglob("*") if path.is_file()]:
        os.chmod(path, 0o600)   # the original is kept read-only
        path.unlink()


def analysis_files_gone(root):
    """An analysis task whose files are gone never takes the paper row from the card's task: the paper is still
    confirmed by its card, and the version stays listed, with no file to open, counted as missing, not pending.
    First its analysis file goes, then every product of the task (one unavailable row)."""
    w = setup(root)
    library = library_of(w)
    paper, children = paper_of(library, w.card["job_id"])
    library.paper_review.open(children["core-card"])
    w.inbox.request_card_analysis(request_id="q1", card_ref=w.card_ref, source_ref=w.source_ref,
                                  user_question=QUESTION)
    version = check_delivered(w, w.worker.run_pending_once())
    job_id = version["job_id"]
    w.worker.places.product_file(job_id, core_bindings(w, job_id)["core-analysis"]["locator"]).unlink()
    for gone in ("analysis", "every product"):
        if gone == "every product":
            delete_products(w, job_id)
        library = library_of(w)
        kinds = {entry["artifact_kind"] for entry in library.core_entries_by_artifact_id.values()
                 if entry["job_id"] == job_id}
        assert ("CORE_ANALYSIS" not in kinds) and (kinds == {"Core_UNAVAILABLE"}) is (gone == "every product"), kinds
        shown = library.get_artifact(paper)
        assert (shown["task"], shown["review_required"]) == (w.card["job_id"], ["core-card"]), (gone, shown)
        listed, = shown["asked_analyses"]
        assert (listed["job_id"], listed["artifact_id"], listed["sha256"]) == (job_id, None, version["sha256"]), listed
        assert listed["based_on_current_card"] and listed["review"]["review_missing"] == ["core-analysis"], listed
        assert shown["analysis_reviews"] == {"total": 1, "confirmed": 0, "pending": 0, "missing": 1}, shown
    receipt = library.paper_review.confirm(paper)
    assert receipt["status"] == "PASS" and receipt["artifact_id"] == paper, receipt


def card_files_gone(root):
    """The card's task loses its products: the analysis task's own files still show under the paper, its original
    named as unavailable, and the analysis is still reviewed on its own. Then the card task's products folder goes
    altogether."""
    import shutil
    w = setup(root)
    w.inbox.request_card_analysis(request_id="q1", card_ref=w.card_ref, source_ref=w.source_ref,
                                  user_question=QUESTION)
    version = check_delivered(w, w.worker.run_pending_once())
    job_id = version["job_id"]
    delete_products(w, w.card["job_id"])
    for gone in ("files", "folder"):
        if gone == "folder":
            shutil.rmtree(w.worker.places.products(w.card["job_id"]))
        library = library_of(w)
        own = {entry["artifact_kind"]: (key, entry) for key, entry in library.core_entries_by_artifact_id.items()
               if entry["job_id"] == job_id}
        assert set(own) == {"CORE_CONTEXT_PACK", "CORE_ANALYSIS", "CORE_JUDGMENT_REVIEW", "CORE_HUMAN_REVIEW"}, own
        analysis_id, analysis = own["CORE_ANALYSIS"]
        assert analysis["source_content_sha256"] == w.card_ref["source_sha256"], analysis
        assert analysis["source_error_code"] and not analysis["row"]["source_file_exists"], analysis
        paper = library.core_row_aliases[analysis_id]
        shown = library.get_artifact(paper)
        assert shown["task"] == w.card["job_id"], shown
        listed, = shown["asked_analyses"]
        assert (listed["artifact_id"], listed["sha256"]) == (analysis_id, version["sha256"]), listed
        library.paper_review.open(analysis_id)
        assert library.paper_review.confirm(analysis_id)["review"]["review_confirmed"]


def inbox_edges(root):
    """A queued analysis is no file: no batch delete, no preview, no import retry. A request stopped between its
    item and its intent says so after a restart, and asking again with the same id queues it."""
    w = setup(root)
    from memorive.documents.inbox.contracts import InboxError
    w.node("analysis")["profile_ref"] = None
    answer = w.inbox.request_card_analysis(request_id="early", card_ref=w.card_ref, source_ref=w.source_ref,
                                           user_question=QUESTION)
    assert answer["status"] == "NOT_READY" and not w.inbox.card_analysis_readiness()["ready"]
    w.node("analysis")["profile_ref"] = "deepseek"
    with pytest.raises(InboxError, match="CARD_ANALYSIS_CARD_CHANGED"):
        w.inbox.request_card_analysis(request_id="bad", card_ref=dict(w.card_ref, sha256="0" * 64),
                                      source_ref=w.source_ref, user_question=QUESTION)
    queued = w.inbox.request_card_analysis(request_id="queued", card_ref=w.card_ref, source_ref=w.source_ref,
                                           user_question=QUESTION)
    card, = [c for c in w.inbox.projection()["cards"] if c["item_id"] == queued["item_id"]]
    assert (card["item_kind"], card["preview_mode"], card["delete_visible"], card["user_question"]) == (
        "CARD_ANALYSIS", "NONE", False, QUESTION), card
    deleted = w.inbox.soft_delete([queued["item_id"]], operation_id="delete-analysis")
    assert deleted["skipped"] == [{"item_id": queued["item_id"], "reason": "CARD_ANALYSIS_STOPPED_FROM_TASK"}]
    check_delivered(w, w.worker.run_pending_once())
    # Stopped after the item was written, before its intent.
    enqueue = w.inbox.store.enqueue_intent

    def stopped(record):
        w.inbox.store.enqueue_intent = enqueue
        raise RuntimeError("stopped before the intent")

    w.inbox.store.enqueue_intent = stopped
    with pytest.raises(RuntimeError):
        w.inbox.request_card_analysis(request_id="half", card_ref=w.card_ref, source_ref=w.source_ref,
                                      user_question=QUESTION)
    w.inbox.recover()
    half, = [item for item in w.inbox.store.list_items() if item.get("request_key") == "desktop:half"]
    assert (half["state"], half["error"]["code"]) == ("ERROR", "INBOX_CARD_ANALYSIS_REQUEST_INCOMPLETE")
    with pytest.raises(InboxError, match="INBOX_IMPORT_RETRY_NOT_ALLOWED"):
        w.inbox.retry_import(half["item_id"], w.root / "source" / "Clock.pdf", retry_id="retry")
    again = w.inbox.request_card_analysis(request_id="half", card_ref=w.card_ref, source_ref=w.source_ref,
                                          user_question=QUESTION)
    assert again["status"] == "QUEUED" and w.inbox.store.read_item(half["item_id"])["state"] == "QUEUED"
    check_delivered(w, w.worker.run_pending_once())


def files_named(value, root):
    """The strings of an answer that name a place in the test's folder: a file of this computer."""
    if isinstance(value, dict):
        return [s for v in value.values() for s in files_named(v, root)]
    if isinstance(value, list):
        return [s for v in value for s in files_named(v, root)]
    return [value] if isinstance(value, str) and os.path.normcase(str(root)) in os.path.normcase(value) else []


def until(true, seconds=60):
    import time
    end = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < end, "it did not happen"
        time.sleep(.05)


def agent(root):
    """An agent asks a question of the card of a paper its connection brought in: memo.outputs gives the card and
    chunks, memo.job_submit queues the question for the desktop, memo.job_status follows the task to its analysis and
    the version it recorded. Reading it confirms nothing; a grant changed meanwhile stops it before the inbox; an action
    taken again after a restart reaches the same task. A question or references the desktop would refuse are refused
    when the action is queued."""
    import shutil
    w = setup(root)
    from memorive.research.workspace import desktop_connections
    from memorive.research.workspace.service import ResearchWorkspace
    desktop_connections.FOLLOW_SECONDS = .05
    folder = root / "connected"
    folder.mkdir()
    shutil.copyfile(root / "source" / "Clock.pdf", folder / "Clock.pdf")
    ws = ResearchWorkspace(root / "workspace", catalog=lambda: [])
    try:
        connection = ws.connections.save("default", "Papers", "folder", str(folder))
        preview = ws.connections.preview(connection["id"], paths=["Clock.pdf"])
        ws.connections.commit(preview["id"], preview["preview_hash"])
        [document] = ws.store.list("connector_document", "default")
        card_item, = [item for item in w.inbox.store.list_items() if item.get("item_kind", "FILE") == "FILE"]
        # The desktop processed this paper for the connection earlier (desktop_connections.submit).
        ws.store.put("connector_document", document["id"], "default", dict(document, processing={"item_id": card_item["item_id"]}))
        client = ws.developer.save({"name": "Agent", "enabled": True, "projects": ["default"],
                                    "connection_ids": [connection["id"]], "scopes": ["read", "automation", "model"]})
        ws.developer.save_automation({"enabled": True, "max_queued": 20}, 0)
        library = library_of(w)
        calls = {"inbox.item_detail": w.inbox.item_detail, "inbox.request_card_analysis": w.inbox.request_card_analysis}
        api = ws.developer

        def submit(request_id, question=QUESTION, refs=None):
            refs = refs or ws.store.get("connector_document", document["id"])["processing"]["card_analysis_refs"]
            return api.call(client["id"], "memo.job_submit", {
                "connection_id": connection["id"], "kind": "analysis_for_card", "source_id": document["id"],
                "question": question, "request_id": request_id, **refs})

        # Queued before the desktop is there; then the grant loses its model scope: the desktop does not take it.
        ws.store.put("connector_document", document["id"], "default", dict(
            ws.store.get("connector_document", document["id"]),
            processing={"item_id": card_item["item_id"], "card_analysis_refs": {"card_ref": w.card_ref, "source_ref": w.source_ref}}))
        early = submit("agent-request-early")
        assert early["status"] == "QUEUED", early
        api.save(dict({k: client[k] for k in ("name", "enabled", "projects", "connection_ids")}, scopes=["read", "automation"]),
                 client["id"], client["revision"])
        desktop_connections.bind(ws, library=library, service=w.service,
                                 desktop_call=lambda method, params: calls[method](**params), stage_inbox_paths=None)
        until(lambda: ws.store.get("connector_action", early["id"])["status"] == "ERROR")
        assert "CLIENT_" in ws.store.get("connector_action", early["id"])["error"]
        assert [item.get("item_kind", "FILE") for item in w.inbox.store.list_items()] == ["FILE"]
        client = api.save(dict({k: client[k] for k in ("name", "enabled", "projects", "connection_ids")},
                               scopes=["read", "automation", "model"]), client["id"], api.client(client["id"])["revision"])
        # memo.outputs gives the card and chunks of the paper's delivered task.
        until(lambda: (ws.store.get("connector_document", document["id"]).get("processing") or {}).get("control_state") == "SUCCEEDED")
        outputs = api.call(client["id"], "memo.outputs", {"connection_id": connection["id"], "source_id": document["id"]})
        refs = outputs["document"]["processing"]["card_analysis_refs"]
        # It names no file of this computer: not the paper's, not the card's in the library.
        assert "path" not in outputs["document"] and len(outputs["items"]) > 1, outputs["items"]
        assert not any("source_path" in item for item in outputs["items"]) and not files_named(outputs, root)
        assert refs == {"card_ref": w.card_ref, "source_ref": w.source_ref}, refs
        with pytest.raises(ValueError, match="CARD_ANALYSIS_SOURCE_MISMATCH"):
            submit("agent-request-other", refs={"card_ref": dict(w.card_ref, source_sha256="F" * 64),
                                                "source_ref": dict(w.source_ref, source_sha256="F" * 64)})
        # The connection checks the question and references by the desktop's rules: refused here, not queued.
        actions = len(ws.store.list("connector_action", "default"))
        bad = {"REFERENCE_INVALID": {"card_ref": dict(w.card_ref, sha256="z" * 64), "source_ref": w.source_ref},
               "SOURCE_MISMATCH": {"card_ref": w.card_ref, "source_ref": dict(w.source_ref, job_id="another-task")}}
        for code, wrong in bad.items():
            with pytest.raises(ValueError, match="^CARD_ANALYSIS_" + code + "$"):
                submit("agent-request-bad", refs=wrong)
        with pytest.raises(ValueError, match="^QUESTION_INVALID$"):
            submit("agent-request-bad", question="?" * 4001)
        assert len(ws.store.list("connector_action", "default")) == actions
        action = submit("agent-request-0001")
        assert submit("agent-request-0001")["id"] == action["id"]
        with pytest.raises(ValueError, match="IDEMPOTENCY_CONFLICT"):
            submit("agent-request-0001", question="Another question?")
        until(lambda: ws.store.get("connector_action", action["id"])["status"] == "DISPATCHED")
        receipt = w.worker.run_pending_once()
        check_delivered(w, receipt)
        status = lambda: api.call(client["id"], "memo.job_status", {"job_id": action["id"]})
        until(lambda: status()["status"] == "COMPLETE")
        seen = status()["analysis"]
        # Nor does the task's status: the analysis without the path of its file in the library.
        assert seen["results"] and not any("source_path" in row for row in seen["results"]) and not files_named(status(), root)
        assert seen["job_id"] == receipt["job_id"] and seen["version"]["based_on_card"] == w.card_ref
        assert seen["version"]["user_question"] == QUESTION and seen["version"]["source_scope"]["sent_blocks"]
        analysis, = [row for row in seen["results"] if row["kind"] == "CORE_ANALYSIS"]
        assert analysis["markdown"].startswith("Custom analysis")
        # The agent read it; nobody confirmed anything.
        state = library.paper_review.path
        assert not state.exists() or not json.loads(state.read_text(encoding="utf-8")).get("subjects")
        # Taken again after a restart (its result not kept): the same request reaches the same task.
        ws.store.put("connector_action", action["id"], "default", dict(ws.store.get("connector_action", action["id"]),
                                                                        status="INTERRUPTED", result=None))
        ws.connections.action_retry(action["id"])
        until(lambda: ws.store.get("connector_action", action["id"])["status"] == "DISPATCHED")
        assert ws.store.get("connector_action", action["id"])["result"]["job_id"] == receipt["job_id"]
        assert w.worker.run_pending_once()["status"] == "IDLE"
        asked = [item for item in w.inbox.store.list_items() if item.get("item_kind") == "CARD_ANALYSIS"]
        assert len(asked) == 1
    finally:
        ws.connector_stop.set()
        if ws.connector_thread:
            ws.connector_thread.join(10)
        ws.close()


def refused_confirm(review, paper, code):
    with pytest.raises(ValueError) as caught:
        review.confirm(paper)
    assert str(caught.value) == code, caught.value


def main(root):
    w = setup(root)
    before = card_task_state(w)
    calls = list(w.models.calls)
    first = ask(w, "desktop:q1")
    assert (first["status"], first["replayed"], first["job_id"]) == ("QUEUED", False, None), first
    again = ask(w, "desktop:q1")
    assert again["replayed"] and (again["item_id"], again["intent_id"]) == (first["item_id"], first["intent_id"])
    refused("CARD_ANALYSIS_REQUEST_CONFLICT", lambda: ask(w, "desktop:q1", "Another question?"))
    receipt = w.worker.run_pending_once()
    check_delivered(w, receipt)
    job_id = receipt["job_id"]
    # Only 06 to 08 ran, one analysis and one check; nothing of the card was made again.
    assert [n for j, n in w.started if j == job_id] == ANALYSIS_IDS
    assert w.models.calls[len(calls):] == ["analysis", "judgment"], w.models.calls
    # The card's task is as it was: its job, its bindings, every file.
    assert card_task_state(w) == before
    item = w.inbox.store.read_item(first["item_id"])
    assert (item["state"], item["job_id"], item["item_kind"]) == ("HANDED_OFF", job_id, "CARD_ANALYSIS")
    # The paper's file is still the only item a duplicate check or the storage sees.
    assert [row.get("item_kind", "FILE") for row in w.inbox.store.active_content_items(
        w.card_ref["source_sha256"], exclude_item_id="")] == ["FILE"]
    done = ask(w, "desktop:q1")
    assert done["replayed"] and done["job_id"] == job_id
    assert w.worker.run_pending_once()["status"] == "IDLE"
    resolved = w.facade.get_job(job_id)["snapshots"]["resolved_task_input"]["content"]
    assert resolved["card_analysis"]["user_question"] == QUESTION and resolved["content_sha256"] == w.card_ref["source_sha256"]


def twice(root):
    w = setup(root)
    versions = []
    for key in ("desktop:a", "desktop:b"):
        ask(w, key)
        versions.append(check_delivered(w, w.worker.run_pending_once()))
    assert versions[0]["job_id"] != versions[1]["job_id"]
    assert versions[0]["based_on_card"] == versions[1]["based_on_card"] == w.card_ref
    assert w.models.calls.count("analysis") == 2


def not_ready(root):
    w = setup(root)
    from memorive.documents.workflow import card_analysis
    items, intents, calls = w.inbox.store.list_items(), w.inbox.store.list_intents(), list(w.models.calls)
    w.node("analysis")["profile_ref"] = None
    answer = ask(w, "desktop:none")
    expected = [{"node_id": "07_ANALYSIS", "reason_code": "MODEL_NOT_CONFIGURED"}]
    assert answer["status"] == "NOT_READY" and answer["readiness"]["blockers"] == expected, answer
    switch = w.node("analysis")["enabled"]
    assert card_analysis.readiness(w.snapshot) == {"ready": False, "blockers": expected, "analysis_on": switch}
    # The analysis step's switch is said with it (the desktop offers a question only while it is on).
    for on in (not switch, switch):
        w.node("analysis")["enabled"] = on
        assert card_analysis.readiness(w.snapshot)["analysis_on"] is on
    w.add_model(config_id="nokey", model_name="nokey-model", credential_status="MISSING")
    w.node("analysis")["profile_ref"] = "nokey"
    answer = ask(w, "desktop:nokey")
    assert answer["readiness"]["blockers"] == [{"node_id": "07_ANALYSIS", "reason_code": "MODEL_CREDENTIAL_MISSING"}]
    assert (w.inbox.store.list_items(), w.inbox.store.list_intents(), w.models.calls) == (items, intents, calls)
    # A card model without its key does not hold up an analysis of a card already made.
    w.node("analysis")["profile_ref"] = "deepseek"
    w.node("card_distill")["profile_ref"] = "nokey"
    assert not w.snapshot()["configuration_ready"]
    assert ask(w, "desktop:ready")["status"] == "QUEUED"
    check_delivered(w, w.worker.run_pending_once())


def refusals(root):
    w = setup(root)
    other = dict(w.card_ref, sha256="0" * 64)
    refused("CARD_ANALYSIS_CARD_CHANGED", lambda: ask(w, "desktop:x", card_ref=other))
    refused("CARD_ANALYSIS_CARD_TASK_NOT_FOUND", lambda: ask(w, "desktop:x", card_ref=dict(w.card_ref, job_id="nojob"),
                                                            source_ref=dict(w.source_ref, job_id="nojob")))
    refused("CARD_ANALYSIS_SOURCE_MISMATCH", lambda: ask(w, "desktop:x",
                                                         source_ref=dict(w.source_ref, source_sha256="1" * 64)))
    refused("CARD_ANALYSIS_QUESTION_INVALID", lambda: ask(w, "desktop:x", "   "))
    refused("CARD_ANALYSIS_REFERENCE_INVALID", lambda: ask(w, "desktop:x", card_ref=dict(w.card_ref, artifact_id="core-analysis")))
    assert [row.get("item_kind", "FILE") for row in w.inbox.store.list_items()] == ["FILE"]
    # A new request checks the question and the references once; the frozen input takes them as checked.
    from memorive.documents.workflow import card_analysis
    checked = []
    for name in ("question_of", "references"):
        def counted(*args, _name=name, _check=getattr(card_analysis, name)):
            checked.append(_name)
            return _check(*args)
        setattr(card_analysis, name, counted)
    # The card's file goes after the request: the task stops at its first step and says which file.
    assert ask(w, "desktop:gone")["status"] == "QUEUED"
    assert checked == ["question_of", "references"], checked
    binding = core_bindings(w, w.card["job_id"])["core-card"]
    card_file = w.worker.places.product_file(w.card["job_id"], binding["locator"])
    kept = card_file.read_bytes()
    card_file.unlink()
    calls = list(w.models.calls)
    failed = w.worker.run_pending_once()
    assert failed["status"] == "FAILED" and failed["error_node_id"] == "06_CONTEXT_PACK", failed
    assert "CARD_ANALYSIS_FILE_MISSING:CORE-CARD" in failed["reason_code"], failed
    assert w.models.calls == calls
    # Back in place, the task page retries it and it is delivered.
    card_file.write_bytes(kept)
    retry = w.tasks.call("current_task.retry", {"job_id": failed["job_id"], "use_source_chunks": False})
    assert retry["resume_from_node_id"] == "06_CONTEXT_PACK"
    check_delivered(w, w.worker.run_pending_once())


def stops(root):
    w = setup(root)
    ask(w, "desktop:stops")
    stop_once(w.executor, "_cross_check_judgment")      # 07 saved
    stop_once(w.executor, "_copy", at=2)                 # one product copied
    stop_once(w.worker, "bind_artifact", at=2)           # one product bound
    stop_once(w.inbox, "record_dispatch_receipt")        # succeeded, the inbox not told yet
    receipt, count = run_to_end(w)
    assert count == 4
    check_delivered(w, receipt)
    assert w.models.calls.count("analysis") == 1 and w.models.calls.count("judgment") == 1, w.models.calls
    assert len(w.facade.list_jobs()["jobs"]) == 2


def revised(root):
    """08 disputes a claim and the analysis is revised; a stop after the check was saved and before the revision
    asks neither model again."""
    w = setup(root, dispute=True)
    import memorive.documents.workflow.analysis_revision as revision_step
    ask(w, "desktop:revise")
    stop_once(revision_step, "complete_analysis_revision")
    receipt, count = run_to_end(w)
    assert count == 1
    version = check_delivered(w, receipt)
    assert w.models.calls.count("judgment") == 2, w.models.calls   # the first check and the check of the change
    stage = w.worker.places.job(receipt["job_id"]) / "core_stages"
    first = json.loads((stage / "08_judgment.json").read_text(encoding="utf-8"))
    assert w.models.calls.count("revision") == 1, (w.models.calls, version["checks"], first["rulings"])
    assert version["checks"]["08_JUDGMENT_CROSS_CHECK"]["revised"] is True
    assert product(w, receipt["job_id"], "core-analysis") == (stage / "08_analysis_revision/analysis.md").read_bytes()
    assert b"in the week it was observed" in product(w, receipt["job_id"], "core-analysis")
    delivered = json.loads(product(w, receipt["job_id"], "core-judgment-review"))
    assert delivered["directed_revision"]["status"] in {"DELTA_PASS", "PASS_WITH_OMISSIONS"}
    assert json.loads((stage / "08_judgment.json").read_text(encoding="utf-8"))["rulings"][0]["agrees"] is False


def revised_delivery_retry(root):
    """08 revised the analysis, then the delivery failed: the retry from the task page starts at 09 and reads back
    the check and the revision; no model is asked again."""
    w = setup(root, dispute=True)
    ask(w, "desktop:revise-deliver")
    stop_once(w.executor, "_copy", at=2, error=OSError("disk went away"))
    failed = w.worker.run_pending_once()
    assert failed["status"] == "FAILED" and failed["failure_stage"] == "delivery", failed
    calls = list(w.models.calls)
    assert calls.count("revision") == 1 and calls.count("judgment") == 2, calls
    retry = w.tasks.call("current_task.retry", {"job_id": failed["job_id"], "use_source_chunks": False})
    assert retry["resume_from_node_id"] == "09_HUMAN_FINAL", retry
    receipt = w.worker.run_pending_once()
    version = check_delivered(w, receipt)
    assert w.models.calls == calls and receipt["predecessor_job_id"] == failed["job_id"]
    assert version["checks"]["08_JUDGMENT_CROSS_CHECK"]["revised"] is True
    assert b"in the week it was observed" in product(w, receipt["job_id"], "core-analysis")


def half_request(root):
    """A request stopped between its inbox item and its intent, asked again while the analysis model is not ready:
    the item is an error, not queued for ever; asked again once the model is back, it is queued (before its intent is
    written) and runs."""
    w = setup(root)
    enqueue = w.inbox.store.enqueue_intent

    def stopped(record):
        w.inbox.store.enqueue_intent = enqueue
        raise RuntimeError("stopped before the intent")

    w.inbox.store.enqueue_intent = stopped
    with pytest.raises(RuntimeError):
        ask(w, "desktop:half")
    half, = [item for item in w.inbox.store.list_items() if item.get("item_kind") == "CARD_ANALYSIS"]
    assert half["state"] == "QUEUED" and not w.inbox.store.has_pending_intent(half["item_id"])
    w.node("analysis")["profile_ref"] = None
    assert ask(w, "desktop:half")["status"] == "NOT_READY"
    half = w.inbox.store.read_item(half["item_id"])
    assert (half["state"], half["error"]["code"]) == ("ERROR", "CARD_ANALYSIS_NOT_READY"), half
    w.node("analysis")["profile_ref"] = "deepseek"
    # It is queued before its intent is written: a worker that takes the intent at once finds it queued.
    seen = []

    def watched(record):
        seen.append(w.inbox.store.read_item(record["item_id"])["state"])
        return enqueue(record)

    w.inbox.store.enqueue_intent = watched
    again = ask(w, "desktop:half")
    w.inbox.store.enqueue_intent = enqueue
    assert seen == ["QUEUED"], seen
    assert again["status"] == "QUEUED" and again["item_id"] == half["item_id"]
    assert w.inbox.store.read_item(half["item_id"])["state"] == "QUEUED"
    check_delivered(w, w.worker.run_pending_once())


def unreadable_records(root):
    """A request's inbox item or intent that cannot be read is not taken as missing, ready or not: the request stops
    with the store's code before the card's task is looked up, and nothing is written over the item. A replay reads
    the item once."""
    import sqlite3
    from contextlib import closing
    w = setup(root)
    from memorive.documents.inbox.contracts import InboxError
    first = ask(w, "desktop:records")
    assert first["status"] == "QUEUED"
    store, looked_up, reads = w.inbox.store, [], []
    get_job, read_item = w.facade.get_job, store.read_item
    w.facade.get_job = lambda job_id: looked_up.append(job_id) or get_job(job_id)
    store.read_item = lambda item_id: reads.append(item_id) or read_item(item_id)
    assert ask(w, "desktop:records")["replayed"] is True and reads == [first["item_id"]]

    def unreadable(table):
        """The row of this request in table holds JSON that is not a record, until restored."""
        with closing(sqlite3.connect(store.database_path)) as db:
            kept, = db.execute(f"SELECT record_json FROM {table} WHERE item_id=?", (first["item_id"],)).fetchone()
            db.execute(f"UPDATE {table} SET record_json='[]' WHERE item_id=?", (first["item_id"],))
            db.commit()

        def restore():
            with closing(sqlite3.connect(store.database_path)) as db:
                db.execute(f"UPDATE {table} SET record_json=? WHERE item_id=?", (kept, first["item_id"]))
                db.commit()
        return restore

    # With the model not ready, a request that took these for missing answered NOT_READY and marked the item an error.
    w.node("analysis")["profile_ref"] = None
    restore = unreadable("outbox")
    with pytest.raises(InboxError, match="INBOX_STORE_RECORD_INVALID"):
        ask(w, "desktop:records")
    restore()
    restore = unreadable("items")
    with pytest.raises(InboxError, match="INBOX_STORE_RECORD_INVALID"):
        w.inbox.request_card_analysis(request_id="records", card_ref=w.card_ref, source_ref=w.source_ref,
                                      user_question=QUESTION)
    restore()
    assert not looked_up and read_item(first["item_id"])["state"] == "QUEUED"
    w.node("analysis")["profile_ref"] = "deepseek"
    assert ask(w, "desktop:records")["replayed"] is True and not looked_up


def card_task_unreadable(root):
    """The job store fails while the card's task is looked up: the request stops with that error, not as a card task
    that is not there (which tells the user to make the card again), and nothing is queued. A task the store does not
    have is still CARD_ANALYSIS_CARD_TASK_NOT_FOUND (refusals)."""
    import sqlite3
    w = setup(root)
    read_job = w.facade.store.read_job

    def locked(job_id):
        raise sqlite3.OperationalError("database is locked")

    w.facade.store.read_job = locked
    with pytest.raises(sqlite3.OperationalError):
        w.inbox.request_card_analysis(request_id="locked", card_ref=w.card_ref, source_ref=w.source_ref,
                                      user_question=QUESTION)
    w.facade.store.read_job = read_job
    assert [row.get("item_kind", "FILE") for row in w.inbox.store.list_items()] == ["FILE"]
    assert w.inbox.request_card_analysis(request_id="locked", card_ref=w.card_ref, source_ref=w.source_ref,
                                         user_question=QUESTION)["status"] == "QUEUED"


def revision_sent_unconfirmed(root):
    """A stop after the revision was bound for sending: the task does not send it again and says so at 08. A retry
    from the task page, the user's choice, reads 08's saved check back and sends only the revision again."""
    w = setup(root, dispute=True)
    import memorive.research.analysis.revision as revision
    from memorive.documents.workflow.worker import CoreWorkerInterrupted
    ask(w, "desktop:unconfirmed")
    original = revision.revise_analysis

    def stopped(*args, **kwargs):
        revision.revise_analysis = original
        raise CoreWorkerInterrupted("stopped while sending the revision")

    revision.revise_analysis = stopped
    receipt, count = run_to_end(w)
    assert count == 1 and receipt["status"] == "FAILED", receipt
    assert receipt["error_node_id"] == "08_JUDGMENT_CROSS_CHECK", receipt
    assert "REVISION_INCOMPLETE_ATTEMPT" in receipt["reason_code"], receipt
    assert "revision" not in w.models.calls
    calls = list(w.models.calls)
    assert calls.count("judgment") == 1, calls
    retry = w.tasks.call("current_task.retry", {"job_id": receipt["job_id"], "use_source_chunks": False})
    assert retry["resume_from_node_id"] == "08_JUDGMENT_CROSS_CHECK", retry
    delivered = w.worker.run_pending_once()
    check_delivered(w, delivered)
    # The revision and the check of its change; not the first check again.
    assert w.models.calls[len(calls):] == ["revision", "judgment"], w.models.calls


def retried(root):
    w = setup(root, fail_analysis_once=True)
    ask(w, "desktop:retry")
    failed = w.worker.run_pending_once()
    assert failed["status"] == "FAILED" and failed["error_node_id"] == "07_ANALYSIS", failed
    retry = w.tasks.call("current_task.retry", {"job_id": failed["job_id"], "use_source_chunks": False})
    assert retry["resume_from_node_id"] == "07_ANALYSIS"
    w.started.clear()
    receipt = w.worker.run_pending_once()
    check_delivered(w, receipt)
    assert receipt["predecessor_job_id"] == failed["job_id"]
    assert [n for _, n in w.started] == ANALYSIS_IDS[1:]
    assert w.models.calls.count("analysis") == 2


def chinese_added(root):
    w = setup(root, han=True)
    ask(w, "desktop:han")
    failed = w.worker.run_pending_once()
    assert failed["status"] == "FAILED" and failed["error_node_id"] == "07_ANALYSIS", failed
    assert "SOURCE_LANGUAGE_DRIFT" in failed["reason_code"], failed


def vectors(root):
    w = setup(root, embedding=True)
    import chromadb
    from memorive.documents.processing.config import COLLECTION
    ask(w, "desktop:vector")
    check_delivered(w, w.worker.run_pending_once(), retrieval="VECTOR", reason=None)
    # Another version of the paper replaced its vectors: the store no longer holds these chunks.
    paper_id = json.loads(product(w, w.card["job_id"], "core-chunks").decode("utf-8").splitlines()[0])["paper_id"]
    client = chromadb.PersistentClient(path=str(w.executor.chroma_dir))
    try:
        client.get_collection(COLLECTION["sandbox"]).delete(where={"paper_id": paper_id})
    finally:
        client.close()
    ask(w, "desktop:store")
    check_delivered(w, w.worker.run_pending_once(), reason="VECTOR_STORE_HOLDS_OTHER_CHUNKS")
    # The settings now embed with another model: the question would be in another space.
    w.node("chunk_embedding")["profile_ref"] = "embed2"
    ask(w, "desktop:model")
    check_delivered(w, w.worker.run_pending_once(), reason="EMBEDDING_MODEL_CHANGED")


SCENARIOS = {
    "main": main,
    "review-base-card": review_base_card,
    "review-full-plan": review_full_plan,
    "hung-under-the-paper": hung_under_the_paper,
    "analysis-files-gone": analysis_files_gone,
    "card-files-gone": card_files_gone,
    "inbox-edges": inbox_edges,
    "agent": agent,
    "twice": twice,
    "not-ready": not_ready,
    "refusals": refusals,
    "stops": stops,
    "revised-delivery-retry": revised_delivery_retry,
    "half-request": half_request,
    "unreadable-records": unreadable_records,
    "card-task-unreadable": card_task_unreadable,
    "revised": revised,
    "revision-sent-unconfirmed": revision_sent_unconfirmed,
    "retried": retried,
    "chinese-added": chinese_added,
    "vectors": vectors,
}


def _source_path():
    for folder in ("source", "tests"):
        if str(DESKTOP / folder) not in sys.path:
            sys.path.insert(0, str(DESKTOP / folder))


def test_the_plan_of_an_analysis_asked_of_a_card():
    _source_path()
    from memorive.desktop.current_task.contracts import default_nodes
    from memorive.documents.workflow.contracts import (
        ANALYSIS_FOR_CARD, BASE_CARD, Core_NODE_IDS, expected_products, expected_review_artifacts, makes_card,
        node_ids_for, plan_definition, plans_analysis, processing_plan)
    full = {"nodes": [{"node_id": node_id} for node_id in Core_NODE_IDS]}
    asked = plan_definition(full, ANALYSIS_FOR_CARD)
    assert asked["processing_plan"] == {"version": 2, "kind": ANALYSIS_FOR_CARD}
    assert processing_plan(asked) == {"version": 2, "kind": ANALYSIS_FOR_CARD, "resumable": True}
    assert list(node_ids_for(asked)) == ANALYSIS_IDS
    assert [row["node_id"] for row in default_nodes(asked)] == ANALYSIS_IDS
    assert plans_analysis(asked) and not makes_card(asked) and makes_card(plan_definition(full, BASE_CARD))
    assert expected_products(asked) == ("core-context-pack", "core-analysis", "core-judgment-review", "core-human-review")
    assert expected_review_artifacts(asked) == ("core-analysis",)
    # The kind is written with version 2 only, and walks 06 to 08 only.
    with pytest.raises(ValueError, match="CORE_WORKFLOW_TOPOLOGY_UNSUPPORTED"):
        processing_plan({**asked, "processing_plan": {"version": 1, "kind": ANALYSIS_FOR_CARD}})
    with pytest.raises(ValueError, match="CORE_WORKFLOW_TOPOLOGY_UNSUPPORTED"):
        processing_plan({**full, "processing_plan": {"version": 2, "kind": ANALYSIS_FOR_CARD}})
    with pytest.raises(ValueError, match="CORE_PROCESSING_PLAN_VERSION_UNSUPPORTED"):
        processing_plan({**asked, "processing_plan": {"version": 3, "kind": ANALYSIS_FOR_CARD}})


def test_an_unavailable_embedding_never_holds_up_an_analysis():
    """It holds up a new card (its 02 would fail); an analysis reads the card's chunks instead, and says why."""
    _source_path()
    from test_workflow_embedding_split import _add_api_model, _node
    from memorive.desktop.current_task.workflow_mapping import build_core_execution_snapshot
    from memorive.desktop.settings.contracts import default_settings
    from memorive.documents.workflow.card_analysis import bind_retrieval
    settings = default_settings()
    _add_api_model(settings, config_id="deepseek", model_name="deepseek-v4-pro")
    _add_api_model(settings, config_id="embed", model_name="bge-m3", connection_status="INVALID")
    for key in ("card_distill", "analysis"):
        _node(settings, key)["profile_ref"] = "deepseek"
    _node(settings, "judgment_review")["enabled"] = False
    _node(settings, "chunk_embedding").update(enabled=True, profile_ref="embed")
    assert build_core_execution_snapshot(settings, settings_revision=1)["readiness_blockers"] == ["chunk_embedding"]
    snapshot = build_core_execution_snapshot(settings, settings_revision=1, plan="analysis_for_card")
    assert snapshot["configuration_ready"] and snapshot["readiness_reasons"] == []
    assert snapshot["workflow_config"]["nodes"]["07_ANALYSIS"]["enabled"] is True
    bound = bind_retrieval(snapshot, {"card_task_embedding": {"enabled": True, "profile_ref": "embed"}})
    context = bound["workflow_config"]["nodes"]["06_CONTEXT_PACK"]
    assert (context["configuration_source"], context["source_chunks_reason"]) == ("SOURCE_CHUNKS", "EMBEDDING_UNAVAILABLE")
    # The other plans keep their snapshot as before: no reasons list.
    assert "readiness_reasons" not in build_core_execution_snapshot(settings, settings_revision=1)


def test_a_plan_this_version_cannot_read_is_never_confirmed(tmp_path):
    _source_path()
    from memorive.documents.library.paper_review import PaperReview
    from memorive.documents.library.product_controller import LibraryProductController
    card = tmp_path / "Card.md"
    card.write_text("# card", encoding="utf-8")
    sha = hashlib.sha256(card.read_bytes()).hexdigest().upper()
    common = {"job_id": "job-new", "artifact_root": str(tmp_path), "source_root": str(tmp_path),
              "source_private_path": str(card), "source_content_sha256": sha,
              "row": {"processing": {"plan": None}}}
    entries = {"paper": dict(common, artifact_kind="CORE_DOCUMENT", private_path=str(card), content_sha256=sha),
               "child": dict(common, artifact_kind="CORE_CARD", private_path=str(card), content_sha256=sha)}
    library = SimpleNamespace(state_root=tmp_path, core_entries_by_artifact_id=entries,
                              core_row_aliases={"child": "paper"}, utc_now=lambda: "2026-12-05T00:00:00Z",
                              read_core_entry_file=LibraryProductController.read_core_entry_file)
    review = PaperReview(library)
    review.open("child")
    metadata = review.metadata("paper")
    assert (metadata["review_required"], metadata["review_missing"], metadata["review_opened"]) == (None, None, False)
    refused_confirm(review, "paper", "PAPER_REVIEW_PLAN_UNSUPPORTED")


def test_analyses_of_an_earlier_card_stay_listed():
    """After the paper got a new card, an analysis of the earlier card is still listed, marked as not of the card
    the row shows."""
    _source_path()
    from memorive.documents.library.product_controller import LibraryProductController
    def entry(kind, sha, asked=None):
        return {"artifact_kind": kind, "content_sha256": sha,
                "row": {"updated_at": sha[:1], **({"card_analysis": asked} if asked else {})}}
    old_card = {"job_id": "job-old", "sha256": "1" * 64}
    new_card = {"job_id": "job-new", "sha256": "2" * 64}
    by_job = {"job-old": [("old-card", entry("CORE_CARD", "1" * 64))],
              "job-new": [("new-card", entry("CORE_CARD", "2" * 64))],
              "job-a": [("a", entry("CORE_ANALYSIS", "3" * 64, {"based_on_card": old_card, "user_question": "q"}))],
              "job-b": [("b", entry("CORE_ANALYSIS", "4" * 64, {"based_on_card": new_card, "user_question": "q"})),
                        ("b-pack", entry("CORE_CONTEXT_PACK", "5" * 64, {"based_on_card": new_card, "user_question": "q"}))]}
    listed = LibraryProductController._asked_analyses(by_job, "job-new")
    assert [(row["artifact_id"], row["based_on_current_card"]) for row in listed] == [("a", False), ("b", True)]
    # A question names the card the row shows with the same task's chunks; a task without both names nothing.
    source = "ab" * 32
    assert LibraryProductController._card_analysis_refs(source, "job-new", by_job["job-new"]) is None
    chunks = by_job["job-new"] + [("new-chunks", entry("CORE_CHUNKS", "6" * 64))]
    assert LibraryProductController._card_analysis_refs(source, "job-new", chunks) == {
        "card_ref": {"source_sha256": source.upper(), "job_id": "job-new", "artifact_id": "core-card", "sha256": "2" * 64},
        "source_ref": {"job_id": "job-new", "source_sha256": source.upper(),
                       "chunks_ref": {"artifact_id": "core-chunks", "sha256": "6" * 64}}}
    assert LibraryProductController._card_analysis_refs(source, "job-b", by_job["job-b"]) is None


@pytest.mark.parametrize("scenario", sorted(SCENARIOS))
def test_card_analysis_flow(tmp_path, scenario):
    env = dict(os.environ, HF_HUB_OFFLINE="1", ANONYMIZED_TELEMETRY="False")
    done = subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()), str(tmp_path), scenario],
                          capture_output=True, env=env, timeout=150)
    assert done.returncode == 0, (done.stdout + done.stderr).decode("utf-8", "replace")


if __name__ == "__main__":
    SCENARIOS[sys.argv[2]](Path(sys.argv[1]).resolve())
