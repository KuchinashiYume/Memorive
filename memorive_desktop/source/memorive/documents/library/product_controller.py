"""LibraryProductController: the library page's library.* methods: processed papers, the files
each one has, opening and exporting them, and the read confirmation (paper_review.py). And the card versions of the
papers (card_versions.py): registering the cards that are no version yet, the version a scope sees, a version by its id,
and a version made from an Agent's card draft, shown for review and adopted by the person (agent_cards.py).
"""
from __future__ import annotations

from memorive.documents.library.bibliography import shown as bibliography_shown
from memorive.documents.library.card_versions import CardVersionDamaged, card_version_id, kept_parent
from memorive.platform.logs.logger import log_error
from memorive.platform.folders import BUILT_IN
from memorive.platform.projection_reads import projection_request, once_per_projection
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import stat
import threading
from typing import Any, Callable, Collection, Mapping

from memorive.sessions.refinement import (
    validate_typed_refinement_item,
)
from memorive.sessions.refinement.brief import (
    validate_brief,
)


LIBRARY_METHODS = frozenset(
    {
        "library.get_contract",
        "library.bootstrap",
        "library.list_artifacts",
        "library.get_artifact",
        "library.get_artifact_bindings",
        "library.get_lineage",
        "library.get_status_counts",
        "library.set_view",
        "library.select",
        "library.resolve_locator",
        "library.validate_external_view",
        "library.open_artifact",
        "library.confirm_refinement_review",
        "library.refinement_review",
        "library.edit_refinement_item",
        "library.restore_refinement_edits",
        "library.refinement_edits_diff",
        "library.confirm_core_review",
        "library.refresh",
        "library.inject_fault",
        "library.restore",
        "library.effect_metrics",
        "library.rename_paper",
        "library.card_view",
        "library.card_source",
        "library.card_version_entry",
        "library.card_version_view",
        "library.open_card_version",
        "library.confirm_card_version",
    }
)

OFFLINE_STATE = "存储位置没有接上"  # of a paper in a storage location that cannot be reached now


def paper_row_id(source_sha256: str) -> str:
    """The id of the row of a paper, which stands for all its jobs."""
    return "core-product-" + hashlib.sha256(f"document\0{source_sha256}".encode("utf-8")).hexdigest()[:24]


SAFE_SUFFIXES = frozenset(
    {
        ".pdf",
        ".md",
        ".txt",
        ".json",
        ".jsonl",
        ".docx",
        ".xlsx",
        ".pptx",
        ".png",
        ".jpg",
        ".jpeg",
        ".tif",
        ".tiff",
    }
)

class LibraryProductError(ValueError):
    pass


def _sha256_json(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest().upper()


class LibraryProductController:
    adapter_kind = "integration_library_synthetic_offline_projection_artifact_registry_zero_access_safe_view_no_launch"

    def __init__(
        self,
        service: Any,
        control_store: Any,
        contract_root: Path,
        fixture_root: Path,
        state_root: Path,
        *,
        include_synthetic_projection: bool = True,
        core_artifact_provider: Callable[[], list[Mapping[str, Any]]] | None = None,
        core_job_artifact_provider: Callable[[str], list[Mapping[str, Any]]] | None = None,
        bibliography: Any = None,
        card_versions: Any = None,
        job_folder: Callable[[str], Path] | None = None,
    ):
        self.bibliography = bibliography
        # The card versions of the library (card_versions.py CardVersions), and the folder of a job, where a job that
        # makes a card keeps its parent version (MaterialPlaces.job). None: no card is registered here.
        self.card_versions = card_versions
        self._job_folder = job_folder
        self._registering = threading.Lock()  # one registration of the library's cards at a time
        self.service = service
        # Where a sync of Zotero has brought a changed original: (held record) -> {connection_id, source_id} or None
        # (research/workspace/desktop_connections.py bind).
        self.reprocess_for: Callable[[Mapping[str, Any]], Mapping[str, str] | None] | None = None
        # Drops what is known of the jobs' product files, so the page's refresh finds a file deleted since (ProductApi).
        self.forget_core_files: Callable[[], None] | None = None
        self.control_store = control_store
        self.contract_root = contract_root.resolve()
        self.fixture_root = fixture_root.resolve()
        self.fixture_file_root = (self.fixture_root / "files").resolve()
        self.state_root = state_root.resolve()
        self.include_synthetic_projection = bool(include_synthetic_projection)
        self._core_artifact_provider = core_artifact_provider
        self._core_job_artifact_provider = core_job_artifact_provider
        self.research_artifact_provider = None
        self._research_artifact_ids = set()
        self.state_root.mkdir(parents=True, exist_ok=True)
        self.state_path = self.state_root / "library_projection.json"
        self.refinement_catalog_path = self.state_root / "refinement_products_v1.json"
        self.refinement_product_root = self.state_root / "refinement_products_private"
        self.refinement_review_state_path = self.state_root / "refinement_review_state_v1.json"
        self.refinement_edit_log_path = self.state_root / "refinement_edit_log_v1.json"
        # Written when the cards were registered at the first normal start (register_card_versions).
        self.card_versions_marker = self.state_root / "card_versions_registered_v1.json"
        self.refinement_product_root.mkdir(parents=True, exist_ok=True)
        self._refinement_lock = threading.RLock()
        self._core_lock = self._refinement_lock  # one catalog publication lock
        from memorive.documents.library.paper_review import PaperReview
        self.paper_review = PaperReview(self)
        if not self.refinement_review_state_path.exists():
            self.refinement_review_state_path.write_text(
                json.dumps(
                    {
                        "schema_version": "DesktopLibraryRefinementReviewState-v1",
                        "artifacts": {},
                    },
                    ensure_ascii=False,
                    indent=2,
                    sort_keys=True,
                )
                + "\n",
                encoding="utf-8",
                newline="\n",
            )
        self._load_refinement_review_state()
        # Sample mode reads the catalog that ships with the repository (fixtures/README.md); the tests check it.
        self._catalog = (
            json.loads((self.fixture_root / "synthetic_library_catalog.json").read_text(encoding="utf-8"))
            if self.include_synthetic_projection
            else {"schema_version": "LibrarySyntheticLibraryCatalog-v1", "synthetic_only": True, "artifacts": []}
        )
        self._boundary = json.loads((self.contract_root / "SafeExternalViewContract.json").read_text(encoding="utf-8"))
        self._rows_by_id = {row["artifact_id"]: deepcopy(row) for row in self._catalog["artifacts"]}
        refinement_catalog = self._load_refinement_catalog()
        self._refinement_entries_by_artifact_id = {
            entry["row"]["artifact_id"]: deepcopy(entry)
            for entry in refinement_catalog["products"]
        }
        self._refinement_artifact_ids = {
            entry["row"]["artifact_id"] for entry in refinement_catalog["products"]
        }
        self.core_entries_by_artifact_id: dict[str, dict[str, Any]] = {}
        self._core_artifact_ids: set[str] = set()
        self.core_row_aliases: dict[str, str] = {}
        for entry in refinement_catalog["products"]:
            self._rows_by_id[entry["row"]["artifact_id"]] = deepcopy(entry["row"])
        self._metrics = {
            "synthetic_fixture_reads": 2 if self.include_synthetic_projection else 0,
            "local_projection_writes": 0,
            "safe_view_validations": 0,
            "safe_view_open_intents": 0,
        }
        if not self.state_path.exists():
            self._save(
                {
                    "schema_version": "LibraryLibraryProjectionState-v1",
                    "revision": 0,
                    "selected_artifact_id": None,
                    "view": "literature",
                    "search": "",
                    "status_filter": "all",
                    "kind_filter": "all",
                    "sort": "updated_desc",
                    "page": 1,
                    "page_size": 4,
                    "locator_history": [],
                    "open_receipts": [],
                }
            )
        self._validate_state(self._load())

    def _core_product_entries(self, source: list[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
        """One entry per product row of the provider, by artifact id: the row the library shows and the
        job's binding (job, file, root, sha256, source document). A row whose binding is not well formed
        stops the sync."""
        entries: dict[str, dict[str, Any]] = {}
        for raw in source:
            if not isinstance(raw, Mapping):
                continue
            artifact_id = str(raw.get("artifact_id") or "")
            job_id = str(raw.get("job_id") or "")
            content_sha256 = str(raw.get("content_sha256") or "").upper()
            private_path = str(raw.get("private_path") or "")
            artifact_root = str(raw.get("artifact_root") or "")
            if (
                not re.fullmatch(r"core-product-[0-9a-f]{24}", artifact_id)
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,191}", job_id)
                or not re.fullmatch(r"[A-F0-9]{64}", content_sha256)
                or not private_path
                or not artifact_root
            ):
                raise LibraryProductError("LIBRARY_Core_ARTIFACT_BINDING_INVALID")
            suffix = Path(private_path).suffix.casefold()
            if suffix not in SAFE_SUFFIXES:
                raise LibraryProductError("LIBRARY_Core_ARTIFACT_SUFFIX_INVALID")
            source_artifact_id = str(raw.get("source_artifact_id") or "")
            display_name = str(raw.get("display_name") or source_artifact_id or "文献处理产物")[:180]
            kind = str(raw.get("kind") or "文献处理产物")[:80]
            source_private_path = str(raw.get("source_private_path") or private_path)
            source_root = str(raw.get("source_root") or artifact_root)
            source_content_sha256 = str(
                raw.get("source_content_sha256") or content_sha256
            ).upper()
            source_file_name = str(
                raw.get("source_file_name") or Path(source_private_path).name
            )
            if (
                not source_private_path
                or not source_root
                or re.fullmatch(r"[A-F0-9]{64}", source_content_sha256) is None
                or not source_file_name
                or Path(source_file_name).name != source_file_name
            ):
                raise LibraryProductError("LIBRARY_Core_SOURCE_BINDING_INVALID")
            raw_product_files = raw.get("product_files")
            if not isinstance(raw_product_files, list) or not raw_product_files:
                raw_product_files = [
                    {
                        "artifact_id": artifact_id,
                        "kind": kind,
                        "file_name": Path(private_path).name,
                    }
                ]
            product_files: list[dict[str, str]] = []
            for product in raw_product_files:
                if not isinstance(product, Mapping):
                    raise LibraryProductError("LIBRARY_Core_PRODUCT_FILE_INVALID")
                product_artifact_id = str(product.get("artifact_id") or "")
                product_kind = str(product.get("kind") or "")[:80]
                product_file_name = str(product.get("file_name") or "")
                if (
                    re.fullmatch(r"core-product-[0-9a-f]{24}", product_artifact_id)
                    is None
                    or not product_kind
                    or not product_file_name
                    or Path(product_file_name).name != product_file_name
                    or Path(product_file_name).suffix.casefold() not in SAFE_SUFFIXES
                ):
                    raise LibraryProductError("LIBRARY_Core_PRODUCT_FILE_INVALID")
                product_files.append(
                    {
                        "artifact_id": product_artifact_id,
                        "kind": product_kind,
                        "file_name": product_file_name,
                    }
                )
            if artifact_id not in {product["artifact_id"] for product in product_files}:
                raise LibraryProductError("LIBRARY_Core_SELECTED_PRODUCT_MISSING")
            updated_at = str(raw.get("updated_at") or self.utc_now())
            size_bytes = int(raw.get("size_bytes") or 0)
            context_pack = (
                raw.get("context_pack")
                if isinstance(raw.get("context_pack"), Mapping)
                else None
            )
            projection_status = str(raw.get("projection_status") or "READY")
            source_error_code = str(raw.get("source_error_code") or "")[:120]
            source_file_exists = bool(raw.get("source_file_exists", True))
            # A paper whose task did not end well has only its review reports here: nothing to confirm.
            status, file_state = ({'CANCELLED':('已取消','任务已取消；核查报告已保存'),
                'FAILED':('执行异常','任务失败；核查报告已保存'), 'PAUSED':('已暂停','任务已暂停；核查报告已保存')}
                .get(raw.get('source_task_state'),('处理中','任务进行中；核查报告已保存'))
                if raw.get('partial_result') else ("待人工复核","文献文件"))
            if context_pack is not None and context_pack.get("truncated") is True:
                file_state = (
                    "整理分析材料 已按 Analysis 容量取舍："
                    f"保留 {int(context_pack.get('retained_estimated_tokens') or 0)} / "
                    f"原始估算 {int(context_pack.get('original_estimated_tokens') or 0)} tokens，"
                    f"丢弃 {int(context_pack.get('dropped_evidence_block_count') or 0)} 个证据块"
                )
            storage = raw.get("storage") if isinstance(raw.get("storage"), Mapping) else None
            if storage is not None and not storage.get("online"):
                file_state = OFFLINE_STATE
            elif not source_file_exists:
                file_state = "源文件不可用" + (f" · {source_error_code}" if source_error_code else "")
            row = {
                "artifact_id": artifact_id,
                "view_snapshot_id": "core-runtime-products-v1",
                "stable_locator": f"memorive://artifact/{artifact_id}",
                "display_name": display_name,
                "mode": "literature",
                "kind": kind,
                "status": status if source_file_exists else "源文件不可用",
                "rights_status": "ALLOWED",
                "privacy_class": "PRIVATE",
                "lineage": [f"job:{job_id}", f"sha256:{content_sha256}"],
                "relative_path": str(raw.get("relative_path") or ""),
                "file_exists": True,
                "file_state": file_state,
                "source_file_name": source_file_name,
                "source_file_exists": source_file_exists,
                "source_error_code": source_error_code,
                # An original that stays in Zotero or Obsidian (storage/external.py): present, missing or changed. A
                # changed one that a sync of the app has brought: what memo.connection_queue (kind process) takes.
                **({"source_held_by": str(raw["source_held_by"]), "source_state": str(raw.get("source_state") or "")}
                   if raw.get("source_held_by") else {}),
                **({"reprocess": reprocess} if raw.get("source_state") == "changed" and self.reprocess_for is not None
                   and (reprocess := self.reprocess_for(raw.get("source_held") or {})) else {}),
                "projection_status": projection_status,
                "products": [product["file_name"] for product in product_files],
                "product_files": deepcopy(product_files),
                "external_target": "",
                "task": job_id,
                "literature_review":deepcopy(raw.get("literature_review")),
                # The plan, how its checks ran and which products are missing (documents/workflow/outcome.py).
                "processing": deepcopy(raw.get("processing")),
                # An analysis asked of a card: the card it was made from, the question, its version record.
                **({"card_analysis": deepcopy(raw["card_analysis"])} if isinstance(raw.get("card_analysis"), Mapping)
                   else {}),
                "partial_result":bool(raw.get('partial_result')),
                "updated_at": updated_at,
                "size_bytes": size_bytes,
                "storage": dict(storage) if storage is not None else None,
            }
            entries[artifact_id] = {
                "row": row,
                "job_id": job_id,
                "source_artifact_id": source_artifact_id,
                "content_sha256": content_sha256,
                "private_path": private_path,
                "artifact_root": artifact_root,
                "source_private_path": source_private_path,
                "source_root": source_root,
                "source_content_sha256": source_content_sha256,
                "artifact_kind": str(raw.get("artifact_kind") or ""),
                "projection_status": projection_status,
                "source_error_code": source_error_code,
            }
        return entries

    def core_job_files(
        self, job_id: str, kinds: Collection[str], optional: Collection[str] = ()
    ) -> list[tuple[str, dict[str, Any], Path, bytes]]:
        """Only this job's rows are built, and the library's own index is left as it is. Each file is read once
        and checked like read_core_artifact; the records are copies, in the provider's order. A file of an optional
        kind that cannot be read or no longer has its recorded bytes is left out; one of the other kinds is an error.
        """
        if self.include_synthetic_projection or self._core_artifact_provider is None:
            entries = self.core_entries_by_artifact_id
        else:
            source = (
                self._core_job_artifact_provider(job_id)
                if self._core_job_artifact_provider is not None
                else self._core_artifact_provider()
            )
            if not isinstance(source, list):
                raise LibraryProductError("LIBRARY_Core_PROVIDER_RESULT_INVALID")
            entries = self._core_product_entries(
                [raw for raw in source if isinstance(raw, Mapping) and str(raw.get("job_id") or "") == job_id]
            )
        files = []
        for artifact_id, entry in entries.items():
            if entry["job_id"] != job_id or entry["artifact_kind"] not in {*kinds, *optional}:
                continue
            try:
                path, data = self.read_core_entry_file(
                    entry,
                    root_field="artifact_root",
                    path_field="private_path",
                    sha256_field="content_sha256",
                    error_scope="ARTIFACT",
                )
            except LibraryProductError:
                if entry["artifact_kind"] in optional:
                    continue
                raise
            files.append((artifact_id, deepcopy(entry), path, data))
        return files

    @once_per_projection
    def _sync_core_artifacts(self) -> None:
        if self.include_synthetic_projection or self._core_artifact_provider is None:
            return
        source = self._core_artifact_provider()
        if not isinstance(source, list):
            raise LibraryProductError("LIBRARY_Core_PROVIDER_RESULT_INVALID")
        entries = self._core_product_entries(source)
        child_entries = dict(entries)
        grouped: dict[str, dict[str, list[tuple[str, dict[str, Any]]]]] = {}
        for child_id, entry in child_entries.items():
            source_key = str(entry["source_content_sha256"])
            grouped.setdefault(source_key, {}).setdefault(entry["job_id"], []).append(
                (child_id, entry)
            )

        document_rows: dict[str, dict[str, Any]] = {}
        aliases: dict[str, str] = {}
        visible_kinds = {
            "CORE_DATA_REVIEW":(5,"DataReview.md"), "CORE_LOGIC_REVIEW":(6,"逻辑分析报告.md"),
            "CORE_CARD": (0, "Card.md"),
            "CORE_ANALYSIS": (1, "Analysis.md"),
            "CORE_RAW_DOCUMENT": (2, "RawMD.md"),
            "CORE_CLEAN_DOCUMENT": (3, "CleanMD.md"),
            "CORE_CHUNKS": (4, "Chunks.jsonl"),
        }
        representative_order = {
            "CORE_CARD": 0,
            "CORE_ANALYSIS": 1,
            "CORE_CLEAN_DOCUMENT": 2,
            "CORE_RAW_DOCUMENT": 3,
            "CORE_CHUNKS": 4,
        }
        for source_key, by_job in grouped.items():
            winning_job_id = self._shown_job(by_job)
            selected = by_job[winning_job_id]
            representative_id, representative = min(
                selected,
                key=lambda item: (
                    representative_order.get(item[1]["artifact_kind"], 99),
                    item[0],
                ),
            )
            logical_id = paper_row_id(source_key)
            if logical_id in child_entries:
                raise LibraryProductError("LIBRARY_CORE_DOCUMENT_ID_COLLISION")

            visible_files = []
            for child_id, entry in selected:
                presentation = visible_kinds.get(entry["artifact_kind"])
                if presentation is None:
                    continue
                order, display_label = presentation
                visible_files.append(
                    {
                        "artifact_id": child_id,
                        "kind": entry["row"]["kind"],
                        "file_name": Path(entry["private_path"]).name,
                        "display_name": display_label,
                        "literature_review":deepcopy(entry["row"].get("literature_review")),
                        "divider_before": False,
                        "role": "product",
                        "_order": order,
                    }
                )
            visible_files.sort(key=lambda item: (item["_order"], item["artifact_id"]))
            for descriptor in visible_files:
                if descriptor["display_name"] in {"RawMD.md", "CleanMD.md", "Chunks.jsonl"}:
                    descriptor["divider_before"] = True
                    break
            for descriptor in visible_files:
                descriptor.pop("_order", None)

            base_row = deepcopy(representative["row"])
            raw_name = str(base_row.get("display_name") or "")
            document_name = raw_name.split(" · ", 1)[0].strip() or str(
                base_row.get("source_file_name") or "文献"
            )
            source_suffix = Path(str(base_row["source_file_name"])).suffix.casefold()
            source_display_name = (
                "PDF.pdf" if source_suffix == ".pdf" else f"Source{source_suffix or '.file'}"
            )
            all_product_files = []
            seen_products: set[str] = set()
            for _child_id, entry in selected:
                for product in entry["row"].get("product_files") or []:
                    product_id = str(product.get("artifact_id") or "")
                    if product_id and product_id not in seen_products:
                        all_product_files.append(deepcopy(product))
                        seen_products.add(product_id)
            updated_at = max(
                str(entry["row"].get("updated_at") or "") for _child_id, entry in selected
            )
            file_state = next(
                (
                    str(entry["row"].get("file_state"))
                    for _child_id, entry in selected
                    if str(entry["row"].get("file_state") or "").startswith("整理分析材料") or entry['row'].get('partial_result')
                    or entry["row"]["file_state"] == OFFLINE_STATE
                ),
                "文献文件",
            )
            base_row.update(
                {
                    "artifact_id": logical_id,
                    "stable_locator": f"memorive://artifact/{logical_id}",
                    "display_name": document_name,
                    "kind": "文献",
                    "lineage": [f"job:{winning_job_id}", f"sha256:{source_key}"],
                    "file_state": file_state,
                    "source_file": {
                        "artifact_id": logical_id,
                        "file_name": base_row["source_file_name"],
                        "display_name": source_display_name,
                        "divider_before": False,
                        "role": "source",
                    },
                    "library_files": visible_files,
                    "products": [str(item.get("file_name") or "") for item in all_product_files],
                    "product_files": all_product_files,
                    "task": winning_job_id,
                    "updated_at": updated_at,
                    "size_bytes": sum(int(entry["row"].get("size_bytes") or 0) for _cid, entry in selected),
                }
            )
            base_row["asked_analyses"] = self._asked_analyses(by_job, winning_job_id)
            base_row["card_analysis_refs"] = self._card_analysis_refs(source_key, winning_job_id, selected)
            document_rows[logical_id] = base_row
            logical_entry = deepcopy(representative)
            logical_entry.update(
                {
                    "row": base_row,
                    "source_artifact_id": "core-document",
                    "artifact_kind": "CORE_DOCUMENT",
                }
            )
            entries[logical_id] = logical_entry
            for job_rows in by_job.values():
                for child_id, _entry in job_rows:
                    aliases[child_id] = logical_id

        with self._core_lock:
            for artifact_id in self._core_artifact_ids:
                self._rows_by_id.pop(artifact_id, None)
            self.core_entries_by_artifact_id = entries
            self._core_artifact_ids = set(document_rows)
            self.core_row_aliases = aliases
            for artifact_id, row in document_rows.items():
                self._rows_by_id[artifact_id] = deepcopy(row)

    @staticmethod
    def _card_jobs(by_job: Mapping[str, list]) -> list[str]:
        """The tasks of a paper that made a card, oldest first. Every row of a task that answered a question asked of
        a card says so (card_analysis), the one row of such a task whose products are gone too (core_products.py,
        from the task's frozen input)."""
        return sorted((job for job, job_rows in by_job.items()
                       if not any(entry["row"].get("card_analysis") for _cid, entry in job_rows)),
                      key=lambda job: (max(str(entry["row"].get("updated_at") or "") for _cid, entry in by_job[job]),
                                       job))

    @classmethod
    def _shown_job(cls, by_job: Mapping[str, list]) -> str:
        """The task a paper row shows: the newest task that made a card. An analysis asked of a card hangs under it
        (asked_analyses) and never takes its place; a paper with nothing but such analyses shows the newest of them."""
        card_jobs = cls._card_jobs(by_job)
        if card_jobs:
            return card_jobs[-1]
        return max(by_job, key=lambda job: (
            max(str(entry["row"].get("updated_at") or "") for _cid, entry in by_job[job]), job))

    @staticmethod
    def _card_analysis_refs(source_key: str, job_id: str, job_rows: list) -> dict[str, Any] | None:
        """What a question asked of the card the row shows names (inbox.request_card_analysis): that card and the
        chunks of the same task, by their delivered hashes. None when the row's task delivered no card or no chunks
        (an analysis task shown alone, a task whose chunks are gone)."""
        hashes = {entry["artifact_kind"]: str(entry["content_sha256"]).upper() for _cid, entry in job_rows
                  if not entry["row"].get("card_analysis")}
        if "CORE_CARD" not in hashes or "CORE_CHUNKS" not in hashes:
            return None
        source = source_key.upper()
        return {"card_ref": {"source_sha256": source, "job_id": job_id, "artifact_id": "core-card",
                             "sha256": hashes["CORE_CARD"]},
                "source_ref": {"job_id": job_id, "source_sha256": source,
                               "chunks_ref": {"artifact_id": "core-chunks", "sha256": hashes["CORE_CHUNKS"]}}}

    @staticmethod
    def _asked_analyses(by_job: Mapping[str, list], card_job_id: str) -> list[dict[str, Any]]:
        """The analyses asked of the paper's cards (documents/workflow/card_analysis.py), oldest first: each
        version's file id, task, hash, the card it was made from, the question and the file id of its own human
        review package (09, with the analysis; the card task's package has the card alone). based_on_current_card says
        whether that card is the one the row shows; an analysis of an earlier card of the paper stays listed. A version
        whose analysis file is gone stays listed too, without a file id (artifact_id None) and with the hash its task
        recorded. Their review states are added when the row is shown (paper_review.py)."""
        shown_card = next((entry["content_sha256"] for _cid, entry in by_job.get(card_job_id, [])
                           if entry["artifact_kind"] == "CORE_CARD"), None)
        versions = []
        for job_id, job_rows in by_job.items():
            asked = next((entry["row"]["card_analysis"] for _cid, entry in job_rows if entry["row"].get("card_analysis")),
                         None)
            if job_id == card_job_id or not asked:
                continue
            analysis_id, analysis = next(((cid, entry) for cid, entry in job_rows
                                          if entry["artifact_kind"] == "CORE_ANALYSIS"), (None, None))
            card = asked["based_on_card"]
            review = next((cid for cid, row in job_rows if row["artifact_kind"] == "CORE_HUMAN_REVIEW"), None)
            versions.append({
                "artifact_id": analysis_id, "job_id": job_id,
                "sha256": analysis["content_sha256"] if analysis else (asked.get("version") or {}).get("sha256"),
                "based_on_card": deepcopy(card), "user_question": asked["user_question"],
                "updated_at": job_rows[0][1]["row"].get("updated_at"), "human_review_artifact_id": review,
                "based_on_current_card": card["job_id"] == card_job_id and card["sha256"] == shown_card,
                "version": deepcopy(asked.get("version")),
            })
        return sorted(versions, key=lambda row: (str(row["updated_at"] or ""), row["job_id"]))

    @staticmethod
    def read_core_entry_file(
        entry: Mapping[str, Any],
        *,
        root_field: str,
        path_field: str,
        sha256_field: str,
        error_scope: str,
    ) -> tuple[Path, bytes]:
        """Read a file the job recorded: it must lie inside its root, be no link, and still have the
        recorded sha256. The content returned is the content that was checked."""
        root = Path(str(entry[root_field]))
        candidate = Path(str(entry[path_field]))
        try:
            root = root.resolve(strict=True)
            attributes = candidate.lstat()
            target = candidate.resolve(strict=True)
        except OSError as error:
            raise LibraryProductError(
                f"LIBRARY_Core_{error_scope}_UNAVAILABLE"
            ) from error
        reparse_mask = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
        if (
            candidate.is_symlink()
            or bool(getattr(attributes, "st_file_attributes", 0) & reparse_mask)
            or not target.is_relative_to(root)
            or not target.is_file()
        ):
            raise LibraryProductError(f"LIBRARY_Core_{error_scope}_PATH_INVALID")
        data = target.read_bytes()
        if hashlib.sha256(data).hexdigest().upper() != entry[sha256_field]:
            raise LibraryProductError(f"LIBRARY_Core_{error_scope}_HASH_MISMATCH")
        return target, data

    def refresh_core_products(self) -> None:
        """Rebuild the index of document products from the jobs now. cached_rows (the home page)
        shows the index as last refreshed; the library page refreshes it on every read."""
        self._sync_core_artifacts()

    # -- card versions (card_versions.py) --

    def start_card_version_registration(self) -> threading.Thread | None:
        """At the first normal start, when the window is attached: registers the library's cards in the background,
        once (register_card_versions with first_start). None when there is nothing to do: sample mode, no card
        versions, or it ran at an earlier start."""
        if (self.card_versions is None or self.include_synthetic_projection or self._core_artifact_provider is None
                or self.card_versions_marker.is_file()):
            return None
        thread = threading.Thread(target=self._register_at_first_start, name="memorive-card-versions", daemon=True)
        thread.start()
        return thread

    def _register_at_first_start(self) -> None:
        try:
            self.register_card_versions(first_start=True)
        except Exception as error:  # noqa: BLE001 -- no marker is written: the next start tries again
            log_error("CARD_VERSIONS", "启动时卡片版本登记没有完成",
                      context={"step": "library/启动时登记卡片版本", "error": self._error_code(error)})

    def register_card_versions(self, *, first_start: bool = False) -> dict[str, int] | None:
        """Registers the delivered cards of the library that are no version of their paper yet (card_versions.py):
        cards made before versions were kept, and cards whose registration did not get through when their job
        ended (the worker noted it pending recovery). It runs at the first normal start (first_start: once; a marker
        in the state folder says it ran) and when the person refreshes the library, never when a paper is opened or
        an Agent reads. Returns {registered, waiting}: waiting counts the cards in a storage location that is not
        connected and those that could not be registered now (logged), which the next refresh tries again, and the
        analyses asked of a card that is no version. None when no card is registered here (sample mode, no card
        versions), when the first start's registration ran before, or when another registration of the library is
        running (it registers the same cards; a refresh does not wait for it).

        A paper's cards are registered oldest first. A card whose job kept the version current when it started is
        registered as its delivery would have been, with that parent. Any other was made before versions were kept:
        no parent, so its entries are all new (cards made then are not matched to each other). The card of the task
        the paper row shows becomes the current version, a delivery's always and an older card's only when the paper
        has none; the others leave the current version as it is, so no card registered late takes the place of a
        newer one. Analyses asked of a card go to that card's version."""
        if self.card_versions is None or self.include_synthetic_projection or self._core_artifact_provider is None:
            return None
        if not self._registering.acquire(blocking=False):
            return None
        try:
            if first_start and self.card_versions_marker.is_file():
                return None
            source = self._core_artifact_provider()
            if not isinstance(source, list):
                raise LibraryProductError("LIBRARY_Core_PROVIDER_RESULT_INVALID")
            grouped: dict[str, dict[str, list[tuple[str, dict[str, Any]]]]] = {}
            for child_id, entry in self._core_product_entries(source).items():
                grouped.setdefault(entry["source_content_sha256"], {}).setdefault(entry["job_id"], []).append(
                    (child_id, entry))
            counts = {"registered": 0, "waiting": 0}
            for source_key, by_job in grouped.items():
                for key, number in self._register_paper_cards(source_key, by_job).items():
                    counts[key] += number
            if first_start:
                self.card_versions_marker.write_text(
                    json.dumps({"schema_version": "LibraryCardVersionsRegistered-v1", "registered_at": self.utc_now(),
                                **counts}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
            return counts
        finally:
            self._registering.release()

    def _register_paper_cards(self, source_key: str, by_job: Mapping[str, list]) -> dict[str, int]:
        counts = {"registered": 0, "waiting": 0}
        shown = self._shown_job(by_job)
        cards = []
        for job in self._card_jobs(by_job):
            kinds = {entry["artifact_kind"]: entry for _cid, entry in by_job[job] if not entry["row"].get("partial_result")}
            if "CORE_CARD" in kinds:
                cards.append(({"source_sha256": source_key, "job_id": job, "artifact_id": "core-card",
                               "sha256": kinds["CORE_CARD"]["content_sha256"]}, kinds))
        try:
            listed = {version["card_version_id"]
                      for version in (self.card_versions.list_versions(source_key) or {}).get("versions", [])}
        except CardVersionDamaged as error:
            self._note_card_wait(error, source_key, None)
            return {"registered": 0, "waiting": len(cards)}
        for card_ref, kinds in cards:
            if card_version_id(card_ref) in listed:
                continue
            storage = kinds["CORE_CARD"]["row"].get("storage")
            if storage is not None and not storage.get("online"):
                # Registered once its location is connected again, never from a file of the same name elsewhere.
                counts["waiting"] += 1
                continue
            try:
                counts["registered"] += self._register_card(card_ref, kinds, shown=card_ref["job_id"] == shown)
            except Exception as error:  # noqa: BLE001 -- one card that cannot be registered leaves the others
                counts["waiting"] += 1
                self._note_card_wait(error, source_key, card_ref["job_id"])
        for job, job_rows in by_job.items():
            asked = next((entry["row"]["card_analysis"] for _cid, entry in job_rows
                          if entry["row"].get("card_analysis")), None)
            if not asked or not isinstance(asked.get("version"), Mapping):
                continue  # none asked, or not delivered
            try:
                if not self.card_versions.add_analyses(asked["based_on_card"], [asked["version"]]):
                    counts["waiting"] += 1  # its card is no version (yet)
            except Exception as error:  # noqa: BLE001 -- as above
                counts["waiting"] += 1
                self._note_card_wait(error, source_key, job)
        return counts

    def _register_card(self, card_ref: Mapping[str, Any], kinds: Mapping[str, Mapping[str, Any]], *,
                       shown: bool) -> bool:
        """Registers one card a job delivered, read from the job's products and checked against their hashes, with
        its chunks (a job that delivered none registers without) and the analysis the job made from it. False when
        the card was a version already: the worker registered it after the paper's versions were listed here."""
        def read(entry: Mapping[str, Any]) -> bytes:
            return self.read_core_entry_file(entry, root_field="artifact_root", path_field="private_path",
                                             sha256_field="content_sha256", error_scope="ARTIFACT")[1]

        job = str(card_ref["job_id"])
        chunks = chunks_ref = None
        if "CORE_CHUNKS" in kinds:
            chunks = [json.loads(line) for line in read(kinds["CORE_CHUNKS"]).decode("utf-8").splitlines()
                      if line.strip()]
            chunks_ref = {"job_id": job, "artifact_id": "core-chunks", "sha256": kinds["CORE_CHUNKS"]["content_sha256"]}
        # As the job's delivery record has it (executor.py): its own analysis is made from its card.
        analyses = ([{"job_id": job, "artifact_id": "core-analysis", "sha256": kinds["CORE_ANALYSIS"]["content_sha256"],
                      "based_on_card": dict(card_ref)}] if "CORE_ANALYSIS" in kinds else [])
        delivered, parent = kept_parent(self._job_folder(job)) if self._job_folder is not None else (False, None)
        return self.card_versions.register(
            card_ref, read(kinds["CORE_CARD"]), chunks, chunks_ref=chunks_ref, parent=parent,
            analysis_versions=analyses, registered_by="delivery" if delivered else "legacy_backfill",
            current=("move" if delivered else "if_none") if shown else "keep")["registered"]

    @staticmethod
    def _error_code(error: BaseException) -> str:
        """A code of ours as it is; any other error by its type, so no path or text of a file goes into a log."""
        text = getattr(error, "code", None) or str(error)
        return text if re.fullmatch(r"[A-Za-z0-9_:-]{1,120}", text) else type(error).__name__

    def _note_card_wait(self, error: BaseException, source_key: str, job_id: str | None) -> None:
        log_error("CARD_VERSIONS", "卡片版本登记待重试",
                  context={"step": "library/登记卡片版本", "error": self._error_code(error),
                           "source_sha256": source_key, "job_id": job_id})

    def visible_card_version(self, scope: Mapping[str, Any], source_sha256: str) -> dict[str, Any]:
        """The version of a paper a scope sees now (card_versions.py resolve_visible_version), with what only the
        library knows of a paper that has no version to give: current_state 'offline' when its cards are in a
        storage location that is not connected, 'analysis_only' when it has analyses asked of cards and no card of
        its own, None when its card waits to be registered or there is no such paper. A version found reads whether
        or not the paper's storage location is connected: its card is kept in the data folder."""
        if self.card_versions is None:
            raise LibraryProductError("CARD_VERSIONS_UNAVAILABLE")
        source = str(source_sha256).upper()
        visible = self.card_versions.resolve_visible_version(scope, source)
        if visible["card_version_id"] is None and visible["current_state"] is None:
            self._sync_core_artifacts()
            rows = [entry["row"] for entry in self.core_entries_by_artifact_id.values()
                    if entry["artifact_kind"] != "CORE_DOCUMENT" and entry["source_content_sha256"] == source]
            if any(row.get("storage") is not None and not row["storage"].get("online") for row in rows):
                visible["current_state"] = "offline"
            elif rows and all(row.get("card_analysis") for row in rows):
                visible["current_state"] = "analysis_only"
        return visible

    def read_card_version(self, source_sha256: str, version_id: str) -> dict[str, Any]:
        """One version of a paper by its id, whichever version is current now, so a reference and a page of entries
        keep reading the version they were made of: the version record (card_versions.py), its card's bytes checked.
        CARD_VERSION_NOT_FOUND when the paper lists no such version, CARD_VERSION_UNAVAILABLE when its files do not
        read as registered."""
        if self.card_versions is None:
            raise LibraryProductError("CARD_VERSIONS_UNAVAILABLE")
        source = str(source_sha256).upper()
        try:
            record = self.card_versions.read_version(source, str(version_id))
            if record is not None:
                self.card_versions.card_snapshot(source, str(version_id))
        except CardVersionDamaged as error:
            raise LibraryProductError("CARD_VERSION_UNAVAILABLE") from error
        if record is None:
            raise LibraryProductError("CARD_VERSION_NOT_FOUND")
        return record

    def core_artifacts(self) -> dict[str, dict[str, Any]]:
        """Every product file by artifact id, read fresh from the jobs. Other packages use this and
        resolve_core_private_artifact, not the controller's fields. Records are copies, with artifact_kind
        (one CORE_DOCUMENT per source document), job_id, content_sha256, source_content_sha256,
        private_path, artifact_root and row (the library row shown).
        """
        self._sync_core_artifacts()
        return deepcopy(self.core_entries_by_artifact_id)

    def _core_entry(self, artifact_id: str) -> Mapping[str, Any]:
        self._sync_core_artifacts()
        entry = self.core_entries_by_artifact_id.get(str(artifact_id or ""))
        if entry is None:
            raise LibraryProductError("LIBRARY_Core_ARTIFACT_NOT_FOUND")
        return entry

    def _reachable_core_entry(self, artifact_id: str) -> Mapping[str, Any]:
        entry = self._core_entry(artifact_id)
        storage = entry["row"].get("storage")
        if storage is not None and not storage["online"]:
            raise LibraryProductError("STORAGE_LOCATION_OFFLINE")
        return entry

    def read_core_artifact(self, artifact_id: str) -> tuple[Path, bytes]:
        """The path and content of a product file, read once. The content is checked against the
        sha256 the job recorded, so it can be handed on as it is."""
        return self.read_core_entry_file(
            self._reachable_core_entry(artifact_id),
            root_field="artifact_root",
            path_field="private_path",
            sha256_field="content_sha256",
            error_scope="ARTIFACT",
        )

    def resolve_core_private_artifact(self, artifact_id: str) -> Path:
        """The path of a product file, after checking that it is still the file the job recorded."""
        return self.read_core_artifact(artifact_id)[0]

    def resolve_core_private_source(self, artifact_id: str) -> Path:
        """The path of the source document a product was made from, checked the same way."""
        path, _content = self.read_core_entry_file(
            self._reachable_core_entry(artifact_id),
            root_field="source_root",
            path_field="source_private_path",
            sha256_field="source_content_sha256",
            error_scope="SOURCE",
        )
        return path

    def resolve_paper_source(self, source_sha256: str) -> Path:
        """The source document of a paper among its products, checked the same way."""
        return self.resolve_core_private_source(paper_row_id(source_sha256))

    def papers_of(self, artifact_ids: Collection[str]) -> list[str]:
        self._sync_core_artifacts()
        papers = []
        for artifact_id in artifact_ids:
            entry = self.core_entries_by_artifact_id.get(str(artifact_id))
            if entry is None:
                raise LibraryProductError("LIBRARY_Core_ARTIFACT_NOT_FOUND")
            if entry["source_content_sha256"] not in papers:
                papers.append(entry["source_content_sha256"])
        return papers

    @staticmethod
    def _validate_refinement_catalog(value: Mapping[str, Any]) -> dict[str, Any]:
        if (
            not isinstance(value, Mapping)
            or set(value) != {"schema_version", "products"}
            or value.get("schema_version") != "DesktopLibraryRefinementProducts-v1"
            or not isinstance(value.get("products"), list)
        ):
            raise LibraryProductError("LIBRARY_REFINEMENT_CATALOG_INVALID")
        accepted = deepcopy(dict(value))
        ids: set[str] = set()
        drafts: set[str] = set()
        required = {"draft_id", "draft_sha256", "private_file", "row"}
        for entry in accepted["products"]:
            if not isinstance(entry, Mapping) or set(entry) != required:
                raise LibraryProductError("LIBRARY_REFINEMENT_ENTRY_INVALID")
            row = entry["row"]
            if not isinstance(row, Mapping):
                raise LibraryProductError("LIBRARY_REFINEMENT_ROW_INVALID")
            artifact_id = row.get("artifact_id")
            draft_id = entry.get("draft_id")
            if (
                not isinstance(artifact_id, str)
                or not artifact_id
                or artifact_id in ids
                or not isinstance(draft_id, str)
                or not draft_id
                or draft_id in drafts
                or not isinstance(entry.get("draft_sha256"), str)
                or not re.fullmatch(r"[0-9A-F]{64}", entry["draft_sha256"])
                or not isinstance(entry.get("private_file"), str)
                or not entry["private_file"]
            ):
                raise LibraryProductError("LIBRARY_REFINEMENT_IDENTITY_INVALID")
            ids.add(artifact_id)
            drafts.add(draft_id)
        return accepted

    def _load_refinement_catalog(self) -> dict[str, Any]:
        if not self.refinement_catalog_path.exists():
            self.refinement_catalog_path.write_text(
                json.dumps(
                    {
                        "schema_version": "DesktopLibraryRefinementProducts-v1",
                        "products": [],
                    },
                    ensure_ascii=False,
                    indent=2,
                    sort_keys=True,
                )
                + "\n",
                encoding="utf-8",
                newline="\n",
            )
        try:
            value = json.loads(self.refinement_catalog_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise LibraryProductError("LIBRARY_REFINEMENT_CATALOG_UNREADABLE") from error
        return self._validate_refinement_catalog(value)

    def _save_refinement_catalog(self, value: Mapping[str, Any]) -> None:
        accepted = self._validate_refinement_catalog(value)
        temporary = self.refinement_catalog_path.with_suffix(".json.next")
        temporary.write_text(
            json.dumps(accepted, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        temporary.replace(self.refinement_catalog_path)

    @staticmethod
    def _validate_refinement_review_state(value: Mapping[str, Any]) -> dict[str, Any]:
        if (
            not isinstance(value, Mapping)
            or set(value) != {"schema_version", "artifacts"}
            or value.get("schema_version") != "DesktopLibraryRefinementReviewState-v1"
            or not isinstance(value.get("artifacts"), Mapping)
        ):
            raise LibraryProductError("LIBRARY_REFINEMENT_REVIEW_STATE_INVALID")
        accepted = deepcopy(dict(value))
        required = {
            "artifact_id",
            "draft_sha256",
            "opened_at",
            "confirmed_at",
        }
        for artifact_id, row in accepted["artifacts"].items():
            if (
                not isinstance(artifact_id, str)
                or not artifact_id
                or not isinstance(row, Mapping)
                or set(row) != required
                or row.get("artifact_id") != artifact_id
                or not isinstance(row.get("draft_sha256"), str)
                or not re.fullmatch(r"[0-9A-F]{64}", row["draft_sha256"])
                or not isinstance(row.get("opened_at"), str)
                or not row["opened_at"]
                or row.get("confirmed_at") is not None
                and not isinstance(row.get("confirmed_at"), str)
            ):
                raise LibraryProductError("LIBRARY_REFINEMENT_REVIEW_RECORD_INVALID")
        return accepted

    def _load_refinement_review_state(self) -> dict[str, Any]:
        try:
            value = json.loads(
                self.refinement_review_state_path.read_text(encoding="utf-8")
            )
        except (OSError, json.JSONDecodeError) as error:
            raise LibraryProductError(
                "LIBRARY_REFINEMENT_REVIEW_STATE_UNREADABLE"
            ) from error
        return self._validate_refinement_review_state(value)

    def _save_refinement_review_state(self, value: Mapping[str, Any]) -> None:
        accepted = self._validate_refinement_review_state(value)
        temporary = self.refinement_review_state_path.with_suffix(".json.next")
        temporary.write_text(
            json.dumps(accepted, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        temporary.replace(self.refinement_review_state_path)

    @staticmethod
    def utc_now() -> str:
        return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace(
            "+00:00", "Z"
        )

    def resolve_refinement_private_artifact(self, artifact_id: str) -> Path:
        return self._refinement_draft(artifact_id)[0]

    def resolve_refinement_readable_artifact(self, artifact_id: str) -> Path:
        from memorive.documents.library.refinement_markdown import readable_name, render
        with self._refinement_lock:
            original, payload = self._refinement_draft(artifact_id)
            entry = self._refinement_entries_by_artifact_id[artifact_id]
            target = original.parent / readable_name(artifact_id, payload["display_name"])
            edits = self._refinement_history(artifact_id, payload)[-1]["edits"]
            content = render(payload, entry["draft_sha256"], edits).encode("utf-8")
            if target.exists() or target.is_symlink():
                attributes = target.lstat()
                if target.is_symlink() or bool(getattr(attributes,"st_file_attributes",0) & 0x400):
                    raise LibraryProductError("LIBRARY_REFINEMENT_READABLE_PATH_INVALID")
                if target.read_bytes() != content:
                    raise LibraryProductError("LIBRARY_REFINEMENT_READABLE_HASH_MISMATCH")
            else:
                import os, uuid
                temporary = target.with_name("." + uuid.uuid4().hex + ".next")
                with temporary.open("xb") as stream:
                    stream.write(content)
                    stream.flush()
                    os.fsync(stream.fileno())
                # Same-directory atomic rename; never replace an existing user file.
                temporary.rename(target)
            return target

    def record_refinement_open(self, artifact_id: str) -> dict[str, Any]:
        self.resolve_refinement_private_artifact(artifact_id)
        with self._refinement_lock:
            state = self._load_refinement_review_state()
            entry = self._refinement_entries_by_artifact_id[artifact_id]
            current = state["artifacts"].get(artifact_id)
            opened_at = current["opened_at"] if current else self.utc_now()
            state["artifacts"][artifact_id] = {
                "artifact_id": artifact_id,
                "draft_sha256": entry["draft_sha256"],
                "opened_at": opened_at,
                "confirmed_at": current.get("confirmed_at") if current else None,
            }
            self._save_refinement_review_state(state)
        return {
            "schema_version": "DesktopLibraryRefinementOpenReceipt-v1",
            "artifact_id": artifact_id,
            "opened_at": opened_at,
            "verified_draft_sha256": entry["draft_sha256"],
            "status": "OPENED",
        }

    # The user's edits to a refinement brief during review: new text, an adopted AI suggestion or an answer
    # to an open question. Kept apart from the draft, whose hash the library pins, as a version log like
    # answer versions (research/workspace/answer_saves.py): version 1 is the model's brief, restoring
    # saves an earlier version as the newest, and nothing is ever removed.
    _EDIT_KINDS = {"adopted": "ai_suggestion", "answer": "open_question"}
    # What a change did, by the field it changed: (set, taken back).
    _EDIT_SOURCES = {"text": ("REWORD", "UNREWORD"), "adopted": ("ADOPT", "UNADOPT"), "answer": ("ANSWER", "UNANSWER")}

    def _load_refinement_edit_log(self) -> dict[str, list[dict[str, Any]]]:
        try:
            value = json.loads(self.refinement_edit_log_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, json.JSONDecodeError) as error:
            raise LibraryProductError("LIBRARY_REFINEMENT_EDITS_UNREADABLE") from error
        return dict(value["artifacts"])

    def _refinement_history(self, artifact_id: str, draft: Mapping[str, Any]) -> list[dict[str, Any]]:
        first = {"number": 1, "saved_at": draft["created_at"], "source": "ORIGINAL", "item": None,
                 "restored_from": None, "edits": {}}
        return [first, *self._load_refinement_edit_log().get(artifact_id, [])]

    def _refinement_draft(self, artifact_id: str) -> tuple[Path, dict[str, Any]]:
        entry = self._refinement_entries_by_artifact_id.get(str(artifact_id or ""))
        if entry is None:
            raise LibraryProductError("LIBRARY_REFINEMENT_ARTIFACT_NOT_FOUND")
        private_file = entry.get("private_file")
        if (
            not isinstance(private_file, str)
            or not private_file
            or Path(private_file).is_absolute()
            or Path(private_file).name != private_file
            or any(part in {"", ".", ".."} for part in Path(private_file).parts)
        ):
            raise LibraryProductError("LIBRARY_REFINEMENT_PRIVATE_PATH_INVALID")
        root = self.refinement_product_root.resolve(strict=True)
        candidate = root / private_file
        try:
            attributes = candidate.lstat()
            target = candidate.resolve(strict=True)
        except OSError as error:
            raise LibraryProductError(
                "LIBRARY_REFINEMENT_PRIVATE_FILE_UNAVAILABLE"
            ) from error
        reparse_mask = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
        if (
            candidate.is_symlink()
            or bool(getattr(attributes, "st_file_attributes", 0) & reparse_mask)
            or not target.is_relative_to(root)
            or not target.is_file()
        ):
            raise LibraryProductError("LIBRARY_REFINEMENT_PRIVATE_FILE_INVALID")
        try:
            payload = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise LibraryProductError(
                "LIBRARY_REFINEMENT_PRIVATE_FILE_UNREADABLE"
            ) from error
        if _sha256_json(payload) != entry["draft_sha256"]:
            raise LibraryProductError("LIBRARY_REFINEMENT_PRIVATE_HASH_MISMATCH")
        return target, payload

    @classmethod
    def _checked_item_edit(cls, edit: Any, kind: str) -> dict[str, Any] | None:
        """An edit that does not fit its item is refused."""
        if edit is None:
            return None
        if not isinstance(edit, Mapping) or not edit or set(edit) - {"text", "adopted", "answer"}:
            raise LibraryProductError("LIBRARY_REFINEMENT_EDIT_INVALID")
        kept: dict[str, Any] = {}
        for key, value in edit.items():
            if key in cls._EDIT_KINDS and cls._EDIT_KINDS[key] != kind:
                raise LibraryProductError("LIBRARY_REFINEMENT_EDIT_INVALID")
            if key == "adopted":
                if value is not True:
                    raise LibraryProductError("LIBRARY_REFINEMENT_EDIT_INVALID")
                kept[key] = True
                continue
            if not isinstance(value, str) or not value.strip() or len(value) > 2_000 or "\x00" in value:
                raise LibraryProductError("LIBRARY_REFINEMENT_EDIT_INVALID")
            kept[key] = value.strip()
        return kept

    def _refinement_review(self, draft_id: str) -> dict[str, Any]:
        """By draft id: the library product, its edits with their history and whether it was reviewed, for the
        session page.
        """
        entry = next((row for row in self._load_refinement_catalog()["products"] if row["draft_id"] == draft_id), None)
        if entry is None:
            return {"schema_version": "DesktopLibraryRefinementReviewView-v1", "draft_id": draft_id,
                    "status": "NOT_REGISTERED"}
        artifact_id = entry["row"]["artifact_id"]
        review = self._load_refinement_review_state()["artifacts"].get(artifact_id)
        history = self._refinement_history(artifact_id, self._refinement_draft(artifact_id)[1])
        return {
            "schema_version": "DesktopLibraryRefinementReviewView-v1",
            "draft_id": draft_id,
            "artifact_id": artifact_id,
            "stable_locator": entry["row"]["stable_locator"],
            "edits": history[-1]["edits"],
            "history": history,
            "review_confirmed": bool(review and review.get("confirmed_at")),
            "status": "PASS",
        }

    def _save_refinement_edits(self, artifact_id: str, original: Path, draft: Mapping[str, Any],
                               after: dict[str, Any], source: str, *, item: int | None = None,
                               restored_from: int | None = None) -> dict[str, Any]:
        """Save after as the next version of the edits (unless it equals the newest), then rewrite a readable
        Markdown already written, unless the user has edited that file."""
        from memorive.documents.library.refinement_markdown import readable_name, render
        history = self._refinement_history(artifact_id, draft)
        before = history[-1]["edits"]
        saved = after != before
        if saved:
            version = {"number": history[-1]["number"] + 1, "saved_at": self.utc_now(), "source": source,
                       "item": item, "restored_from": restored_from, "edits": after}
            everything = self._load_refinement_edit_log()
            everything[artifact_id] = [*history[1:], version]
            temporary = self.refinement_edit_log_path.with_suffix(".json.next")
            temporary.write_text(json.dumps({"schema_version": "DesktopLibraryRefinementEditLog-v1",
                                             "artifacts": everything}, ensure_ascii=False, indent=2, sort_keys=True)
                                 + "\n", encoding="utf-8", newline="\n")
            temporary.replace(self.refinement_edit_log_path)
            history.append(version)
            digest = self._refinement_entries_by_artifact_id[artifact_id]["draft_sha256"]
            readable = original.parent / readable_name(artifact_id, draft["display_name"])
            if readable.is_file() and readable.read_bytes() == render(draft, digest, before).encode("utf-8"):
                next_file = readable.with_name("." + readable.name + ".next")
                next_file.write_bytes(render(draft, digest, after).encode("utf-8"))
                next_file.replace(readable)
        return {"schema_version": "DesktopLibraryRefinementEditReceipt-v1", "artifact_id": artifact_id,
                "saved": saved, "edits": history[-1]["edits"], "history": history, "status": "PASS"}

    def _edit_refinement_item(self, artifact_id: str, item: Any, edit: Any) -> dict[str, Any]:
        """None takes the edit back."""
        with self._refinement_lock:
            original, draft = self._refinement_draft(artifact_id)
            items = (draft["brief"]["items"] if draft.get("schema_version") == "DesktopSessionRefinementDraft-v4"
                     else None)
            if items is None or isinstance(item, bool) or not isinstance(item, int) or not 0 <= item < len(items):
                raise LibraryProductError("LIBRARY_REFINEMENT_EDIT_INVALID")
            kept = self._checked_item_edit(edit, items[item]["kind"])
            before = self._refinement_history(artifact_id, draft)[-1]["edits"]
            after = {key: value for key, value in before.items() if key != str(item)}
            if kept is not None:
                after[str(item)] = kept
            old, new = before.get(str(item), {}), kept or {}
            changed = next((key for key in self._EDIT_SOURCES if old.get(key) != new.get(key)), "text")
            source = self._EDIT_SOURCES[changed][0 if new.get(changed) else 1]
            return self._save_refinement_edits(artifact_id, original, draft, after, source, item=item)

    def _restore_refinement_edits(self, artifact_id: str, number: Any) -> dict[str, Any]:
        """Save the edits of an earlier version as the newest version (version 1: the model's brief again)."""
        with self._refinement_lock:
            original, draft = self._refinement_draft(artifact_id)
            history = self._refinement_history(artifact_id, draft)
            chosen = next((row for row in history if row["number"] == number and not isinstance(number, bool)), None)
            if chosen is None:
                raise LibraryProductError("LIBRARY_REFINEMENT_EDIT_VERSION_NOT_FOUND")
            return self._save_refinement_edits(artifact_id, original, draft, dict(chosen["edits"]), "RESTORE",
                                               restored_from=number)

    def _refinement_edits_diff(self, artifact_id: str, from_number: Any, to_number: Any) -> dict[str, Any]:
        from memorive.documents.library.refinement_markdown import render
        from memorive.platform.text_diff import line_diff
        _original, draft = self._refinement_draft(artifact_id)
        history = {row["number"]: row for row in self._refinement_history(artifact_id, draft)}
        if from_number not in history or to_number not in history or isinstance(from_number, bool) \
                or isinstance(to_number, bool):
            raise LibraryProductError("LIBRARY_REFINEMENT_EDIT_VERSION_NOT_FOUND")
        digest = self._refinement_entries_by_artifact_id[artifact_id]["draft_sha256"]
        text = lambda number: render(draft, digest, history[number]["edits"])   # noqa: E731
        return {"schema_version": "DesktopLibraryRefinementEditDiff-v1", "artifact_id": artifact_id,
                "from_number": from_number, "to_number": to_number,
                "blocks": line_diff(text(from_number), text(to_number))}

    def _confirm_refinement_review(self, artifact_id: str) -> dict[str, Any]:
        self.resolve_refinement_private_artifact(artifact_id)
        with self._refinement_lock:
            state = self._load_refinement_review_state()
            current = state["artifacts"].get(artifact_id)
            expected = self._refinement_entries_by_artifact_id[artifact_id][
                "draft_sha256"
            ]
            if current is None or current.get("draft_sha256") != expected:
                raise LibraryProductError("LIBRARY_REFINEMENT_OPEN_REQUIRED")
            confirmed_at = current.get("confirmed_at") or self.utc_now()
            current["confirmed_at"] = confirmed_at
            self._save_refinement_review_state(state)
        return {
            "schema_version": "DesktopLibraryRefinementReviewReceipt-v1",
            "artifact_id": artifact_id,
            "opened_at": current["opened_at"],
            "confirmed_at": confirmed_at,
            "verified_draft_sha256": expected,
            "status": "REVIEW_CONFIRMED",
        }

    def register_refinement_draft(self, draft: Mapping[str, Any]) -> dict[str, Any]:
        """A v4 draft holds a conversation brief (sessions/refinement/brief.py).
        COMPATIBILITY (兼容): a v3 draft, made before v2.00, holds one typed item per message. Both are
        registered and opened; only v4 drafts are made now.
        """

        if not isinstance(draft, Mapping):
            raise LibraryProductError("LIBRARY_REFINEMENT_DRAFT_INVALID")
        accepted = deepcopy(dict(draft))
        version = accepted.get("schema_version")
        required = {
            "draft_id",
            "task_id",
            "display_name",
            "local_projection_id",
            "source_snapshot_sha256",
            "created_at",
        }
        if (
            version not in {"DesktopSessionRefinementDraft-v3", "DesktopSessionRefinementDraft-v4"}
            or not required <= set(accepted)
            or not all(
                isinstance(accepted.get(field), str) and accepted[field].strip()
                for field in required
            )
            or version == "DesktopSessionRefinementDraft-v3"
            and (not isinstance(accepted.get("items"), list) or not accepted["items"])
        ):
            raise LibraryProductError("LIBRARY_REFINEMENT_DRAFT_FIELDS_INVALID")
        try:
            if version == "DesktopSessionRefinementDraft-v4":
                accepted["brief"] = validate_brief(accepted.get("brief"))
                item_count = len(accepted["brief"]["items"])
            else:
                accepted["items"] = [
                    validate_typed_refinement_item(item) for item in accepted["items"]
                ]
                item_count = len(accepted["items"])
        except Exception as error:
            raise LibraryProductError("LIBRARY_REFINEMENT_TYPED_ITEMS_INVALID") from error
        draft_sha256 = _sha256_json(accepted)
        artifact_id = "refinement-product-" + hashlib.sha256(
            accepted["draft_id"].encode("utf-8")
        ).hexdigest()[:24]
        private_name = f"{artifact_id}.json"
        destination = self.refinement_product_root / private_name
        raw = json.dumps(
            accepted,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        ) + "\n"
        row = {
            "artifact_id": artifact_id,
            "view_snapshot_id": "local-refinement-products-v1",
            "stable_locator": f"memorive://artifact/{artifact_id}",
            "display_name": accepted["display_name"],
            "mode": "memorive",
            "kind": "对话分析",
            "status": "待复核",
            "rights_status": "ALLOWED",
            "privacy_class": "PRIVATE",
            "lineage": [
                f"session:{accepted['local_projection_id']}",
                f"snapshot:{accepted['source_snapshot_sha256']}",
            ],
            "relative_path": f"refinement_products_private/{private_name}",
            "file_exists": True,
            "file_state": "精炼结果",
            "products": [f"精炼条目 {item_count} 项"],
            "external_target": "",
            "task": accepted["task_id"],
            "updated_at": accepted["created_at"],
            "size_bytes": len(raw.encode("utf-8")),
        }
        with self._refinement_lock:
            catalog = self._load_refinement_catalog()
            existing = next(
                (
                    entry
                    for entry in catalog["products"]
                    if entry["draft_id"] == accepted["draft_id"]
                ),
                None,
            )
            if existing is not None:
                if existing["draft_sha256"] != draft_sha256:
                    raise LibraryProductError("LIBRARY_REFINEMENT_DRAFT_CONFLICT")
                self._rows_by_id[artifact_id] = deepcopy(existing["row"])
                self._refinement_entries_by_artifact_id[artifact_id] = deepcopy(existing)
                self._refinement_artifact_ids.add(artifact_id)
                return {
                    "schema_version": "DesktopLibraryRefinementRegistrationReceipt-v1",
                    "artifact_id": artifact_id,
                    "stable_locator": existing["row"]["stable_locator"],
                    "replayed": True,
                    "status": "PASS",
                }
            temporary = destination.with_suffix(".json.next")
            if destination.exists() or temporary.exists():
                raise FileExistsError("LIBRARY_REFINEMENT_PRIVATE_FILE_COLLISION")
            temporary.write_text(raw, encoding="utf-8", newline="\n")
            temporary.replace(destination)
            entry = {
                "draft_id": accepted["draft_id"],
                "draft_sha256": draft_sha256,
                "private_file": private_name,
                "row": row,
            }
            try:
                catalog["products"].append(entry)
                self._save_refinement_catalog(catalog)
            except Exception:
                destination.unlink(missing_ok=True)
                raise
            self._rows_by_id[artifact_id] = deepcopy(row)
            self._refinement_entries_by_artifact_id[artifact_id] = deepcopy(entry)
            self._refinement_artifact_ids.add(artifact_id)
            self._metrics["local_projection_writes"] += 2
            return {
                "schema_version": "DesktopLibraryRefinementRegistrationReceipt-v1",
                "artifact_id": artifact_id,
                "stable_locator": row["stable_locator"],
                "replayed": False,
                "status": "PASS",
            }

    @staticmethod
    def _require_keys(params: Mapping[str, Any], required: set[str], optional: set[str] | None = None) -> None:
        optional = optional or set()
        keys = set(params)
        if not required <= keys or keys - required - optional:
            raise LibraryProductError("LIBRARY_PRODUCT_PARAMS_INVALID")

    @staticmethod
    def _validate_state(state: Mapping[str, Any]) -> None:
        required = {
            "schema_version", "revision", "selected_artifact_id", "view", "search", "status_filter",
            "kind_filter", "sort", "page", "page_size", "locator_history", "open_receipts",
        }
        if set(state) != required or state.get("schema_version") != "LibraryLibraryProjectionState-v1":
            raise LibraryProductError("LIBRARY_STATE_FIELDS_INVALID")
        if not isinstance(state.get("revision"), int) or state["revision"] < 0:
            raise LibraryProductError("LIBRARY_STATE_REVISION_INVALID")
        if state.get("view") not in {"literature", "memorive"}:
            raise LibraryProductError("LIBRARY_STATE_VIEW_INVALID")
        if not isinstance(state.get("locator_history"), list) or not isinstance(state.get("open_receipts"), list):
            raise LibraryProductError("LIBRARY_STATE_COLLECTION_INVALID")

    def _load(self) -> dict[str, Any]:
        state = json.loads(self.state_path.read_text(encoding="utf-8"))
        self._validate_state(state)
        return state

    def _save(self, state: dict[str, Any]) -> None:
        state["revision"] = int(state.get("revision", -1)) + 1
        self._validate_state(state)
        temporary = self.state_path.with_suffix(".json.next")
        temporary.write_text(json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
        temporary.replace(self.state_path)
        self._metrics["local_projection_writes"] += 1

    @staticmethod
    def _lineage_value(row: Mapping[str, Any], prefix: str) -> str:
        lineage = row.get("lineage")
        if not isinstance(lineage, list):
            return ""
        match = next(
            (value for value in lineage if isinstance(value, str) and value.startswith(prefix)),
            "",
        )
        return match[len(prefix) :] if match else ""

    @staticmethod
    def _refinement_item_count(row: Mapping[str, Any]) -> int:
        products = row.get("products")
        if not isinstance(products, list):
            return 0
        for value in products:
            match = re.search(r"(\d+)\s*项", str(value))
            if match:
                return int(match.group(1))
        return 0

    def _refinement_metadata(self, artifact_id: str) -> dict[str, Any]:
        entry = self._refinement_entries_by_artifact_id.get(artifact_id)
        if entry is None:
            return {}
        row = entry["row"]
        review = self._load_refinement_review_state()["artifacts"].get(artifact_id)
        from memorive.documents.library.refinement_markdown import readable_name
        readable = readable_name(artifact_id, row["display_name"])
        return {
            "product_kind": "SESSION_REFINEMENT",
            "readable_format": "MARKDOWN",
            "readable_filename": readable,
            "relative_path": "refinement_products_private/" + readable,
            "draft_id": entry["draft_id"],
            "draft_sha256": entry["draft_sha256"],
            "source_session_id": self._lineage_value(row, "session:"),
            "source_snapshot_sha256": self._lineage_value(row, "snapshot:"),
            "item_count": self._refinement_item_count(row),
            "task_id": row["task"],
            "private_storage": True,
            "direct_file_open_supported": True,
            "review_opened": review is not None,
            "review_opened_at": review.get("opened_at") if review else None,
            "review_confirmed": bool(review and review.get("confirmed_at")),
            "review_confirmed_at": review.get("confirmed_at") if review else None,
        }

    def _core_metadata(self, artifact_id: str) -> dict[str, Any]:
        entry = self.core_entries_by_artifact_id.get(artifact_id)
        if entry is None:
            return {}
        return {
            "product_kind": "Core_ARTIFACT",
            "job_id": entry["job_id"],
            "source_artifact_id": entry["source_artifact_id"],
            "artifact_kind": entry["artifact_kind"],
            "content_sha256": entry["content_sha256"],
            "projection_status": str(entry.get("projection_status") or "READY"),
            "source_error_code": str(entry.get("source_error_code") or ""),
            "private_storage": True,
            "direct_file_open_supported": True,
            **self.paper_review.metadata(artifact_id),
        }

    @staticmethod
    def _paper_source(row: Mapping[str, Any]) -> str | None:
        """The sha256 of a paper row's PDF (its lineage names it); None for any other row."""
        if row.get("kind") != "文献":
            return None
        return next((str(item)[len("sha256:"):].upper() for item in row.get("lineage") or [] if str(item).startswith("sha256:")), None)

    def _public(self, row: Mapping[str, Any]) -> dict[str, Any]:
        result = deepcopy(dict(row))
        source = self._paper_source(row) if self.bibliography is not None else None
        if source:
            # display_name is the name the file had when it came in (its product file is named [PDF][<id>] …).
            result.update(bibliography_shown(self.bibliography.of(source), str(row.get("display_name") or "")))
        result.update(self._refinement_metadata(str(row.get("artifact_id") or "")))
        result.update(self._core_metadata(str(row.get("artifact_id") or "")))
        if result.get("review_confirmed"):
            result["status"] = "复核通过"
            result["updated_at"] = result.get("review_confirmed_at") or result["updated_at"]
        if result.get('product_kind') == 'Core_ARTIFACT' and isinstance(result.get('asked_analyses'), list):
            # Each analysis asked of the card is reviewed on its own; the paper's confirmation never covers it.
            for version in result['asked_analyses']:
                version['review'] = self.paper_review.analysis_metadata(version['artifact_id'])
            current = [version for version in result['asked_analyses'] if version['based_on_current_card']]
            confirmed = sum(1 for version in current if version['review']['review_confirmed'])
            # A version whose analysis file is gone cannot be reviewed: it is counted apart, not as pending.
            missing = sum(1 for version in current if version['review']['review_missing'])
            result['analysis_reviews'] = {'total': len(current), 'confirmed': confirmed,
                                          'pending': len(current) - confirmed - missing, 'missing': missing}
        if result.get('product_kind') == 'Core_ARTIFACT':
            file_states = result.get('file_review_states', {})
            for field in ('product_files', 'library_files'):
                for descriptor in result.get(field, []):
                    descriptor['review_status'] = file_states.get(descriptor['artifact_id'], '待人工复核')
            result['file_state'] = '文件已变化，待重新核对' if result.get('review_files_valid') is False else (
                '复核通过' if result.get('review_confirmed') else result['file_state'])
        result["public_safe_projection"] = row["privacy_class"] == "PUBLIC_SAFE"
        result["canonical_registry_row_included"] = False
        result["absolute_path_included"] = False
        result["raw_private_content_included"] = False
        return result

    def core_activity_rows(self) -> list[dict[str, Any]]:
        """Return public-safe Core artifact metadata for Work Log projection."""

        self._sync_core_artifacts()
        rows = []
        for artifact_id in sorted(self._core_artifact_ids):
            row = self._rows_by_id[artifact_id]
            metadata = self._core_metadata(artifact_id)
            rows.append(
                {
                    "artifact_id": artifact_id,
                    "stable_locator": row["stable_locator"],
                    "display_name": row["display_name"],
                    # The paper the file belongs to, named as the library's paper row names it; the
                    # product file rows below keep it (reports group a paper's files under it).
                    "document_name": str(row["display_name"]).split(" · ", 1)[0].strip()
                    or str(row.get("source_file_name") or ""),
                    "task_id": metadata["job_id"],
                    "status": row["status"],
                    "kind": row["kind"],
                    "updated_at": row["updated_at"],
                    "content_sha256": metadata["content_sha256"],
                    "source_artifact_id": metadata["source_artifact_id"],
                    "projection_status": str(metadata.get("projection_status") or "READY"),
                    "source_error_code": str(metadata.get("source_error_code") or ""),
                    "source_file_exists": bool(row.get("source_file_exists", True)),
                    "raw_private_content_included": False,
                }
            )
        files = []
        for row in rows:
            folder = self._rows_by_id[row['artifact_id']]
            products = folder.get('product_files') or []
            if not products:
                files.append(row)
            for product in products:
                artifact_id = product['artifact_id']
                entry = self.core_entries_by_artifact_id.get(artifact_id, {})
                files.append({**row, 'artifact_id':artifact_id,
                    'stable_locator':f'memorive://artifact/{artifact_id}',
                    'display_name':product['file_name'],
                    'kind':product.get('kind', row['kind']),
                    'source_artifact_id':entry.get('source_artifact_id', artifact_id),
                    'content_sha256':entry.get('content_sha256'),
                    'source_file_exists':entry.get('row',{}).get('source_file_exists',row['source_file_exists'])})
        return files

    def refinement_activity_rows(self) -> list[dict[str, Any]]:
        """Return metadata-only rows for cross-page lifecycle projection."""

        rows = []
        for artifact_id in sorted(self._refinement_artifact_ids):
            row = self._rows_by_id[artifact_id]
            metadata = self._refinement_metadata(artifact_id)
            rows.append(
                {
                    "artifact_id": artifact_id,
                    "stable_locator": row["stable_locator"],
                    "display_name": row["display_name"],
                    "task_id": metadata["task_id"],
                    "status": "复核通过" if metadata["review_confirmed"] else row["status"],
                    "item_count": metadata["item_count"],
                    "updated_at": row["updated_at"],
                    "draft_id": metadata["draft_id"],
                    "draft_sha256": metadata["draft_sha256"],
                    "source_session_id": metadata["source_session_id"],
                    "source_snapshot_sha256": metadata["source_snapshot_sha256"],
                    "raw_private_content_included": False,
                }
            )
        return rows

    def rename_paper(self, artifact_id: str, short_name: Any) -> dict[str, Any]:
        """The user's short name of a paper ("" goes back to the one made from its bibliography). Its id and its
        folders stay as they are."""
        if self.bibliography is None:
            raise LibraryProductError("LIBRARY_BIBLIOGRAPHY_UNAVAILABLE")
        self._sync_core_artifacts()
        row = self._rows_by_id.get(self.core_row_aliases.get(artifact_id, artifact_id))
        source = self._paper_source(row) if row is not None else None
        if source is None:
            raise LibraryProductError("LIBRARY_ARTIFACT_NOT_FOUND")
        try:
            self.bibliography.rename(source, short_name, file_name=str(row.get("display_name") or ""))
        except ValueError as error:
            raise LibraryProductError(str(error)) from None
        return {"status": "RENAMED", "artifact": self.get_artifact(artifact_id)}

    def remember_bibliography(self, sha256: str, document: Mapping[str, Any]) -> None:
        """The bibliography a connected app gave for a paper (research/workspace/desktop_connections.py): its title,
        creators, year, DOI, Zotero's keys and Short Title; the short name is made from them unless the user set one."""
        if self.bibliography is None:
            return
        zotero = {k: str(document[v]) for k, v in (("library", "library_id"), ("item", "item_key"), ("attachment", "attachment_key"))
                  if document.get(v)}
        self.bibliography.remember(sha256, title=str(document.get("title") or ""), creators=document.get("creators") or [],
                                   year=str(document.get("year") or ""), date=str(document.get("date") or ""),
                                   doi=str(document.get("doi") or ""), short_title=str(document.get("short_title") or ""),
                                   zotero=zotero)

    def get_artifact(self, artifact_id: str) -> dict[str, Any]:
        """One library row as the library page shows it. The id of a product file gives the row of
        its document, with the file's own kind and hash."""
        self._sync_research_artifacts()
        self._sync_core_artifacts()
        resolved_id = self.core_row_aliases.get(artifact_id, artifact_id)
        row = self._rows_by_id.get(resolved_id)
        if row is None:
            raise LibraryProductError("LIBRARY_ARTIFACT_NOT_FOUND")
        public = self._public(row)
        if resolved_id != artifact_id:
            child = self.core_entries_by_artifact_id.get(artifact_id)
            if child is not None:
                public.update(
                    {
                        "source_artifact_id": child["source_artifact_id"],
                        "artifact_kind": child["artifact_kind"],
                        "content_sha256": child["content_sha256"],
                    }
                )
                asked = child["row"].get("card_analysis")
                if asked:
                    # A file of an analysis asked of the card: its own task and version, and for the analysis itself
                    # its own review (paper_review.py), not the paper's.
                    public.update({"job_id": child["job_id"], "task": child["job_id"], "card_analysis": deepcopy(asked)})
                    if self.paper_review.asked_analysis(artifact_id) is not None:
                        review = self.paper_review.analysis_metadata(artifact_id)
                        public.update(review, status="复核通过" if review["review_confirmed"] else "待人工复核")
        return public

    def _service_ready(self) -> bool:
        health = self.service.call("service.health", {})
        return (
            isinstance(health, dict)
            and health.get("schema_version") == "ApplicationServiceHealth-v1"
            and health.get("protocol_version") == "1.0"
            and all(health.get(key) == 0 for key in ("external_network_calls", "external_model_calls", "credential_value_reads"))
        )

    def _contract(self) -> dict[str, Any]:
        names = (
            "LibraryAssetIdentityContract.json",
            "LibraryLineageRightsStatusContract.json",
            "LibraryLocatorFallbackContract.json",
            "SafeExternalViewContract.json",
            "LibraryLibraryActionStateContract.json",
            "LibraryFaultDenominator.json",
            "LibraryAcceptanceDenominator.json",
            "CanonicalArtifactRegistryReadOnlyBoundary.json",
        )
        contracts = {name: json.loads((self.contract_root / name).read_text(encoding="utf-8")) for name in names}
        return {
            "schema_version": "LibraryLibraryProductContract-v1",
            "method_count": len(LIBRARY_METHODS),
            "methods": sorted(LIBRARY_METHODS),
            "contracts": contracts,
            "actions": ["open_artifact", "resolve_locator"],
            "queries": ["list_artifacts", "get_artifact_bindings"],
            "events": ["artifact_bound", "view_snapshot_changed"],
            "receipts": ["secure_open_receipt", "locator_resolution_receipt"],
            "identities": ["artifact_id", "view_snapshot_id", "stable_locator"],
            "canonical_artifact_registry_access": "ZERO_ACTUAL_ACCESS_SYNTHETIC_H0_BOUND_PROJECTION_ONLY",
            "external_view_execution": "DISABLED_VALIDATE_ONLY",
            "status": "PASS",
        }

    def cached_rows(self) -> list[dict[str, Any]]:
        """A copy of the library rows as last refreshed, without asking the jobs again."""
        # Publishers replace several entries together. Readers consume one
        # generation without holding the lock during sorting or UI projection.
        with self._core_lock:
            return deepcopy(list(self._rows_by_id.values()))

    def _list(self, params: Mapping[str, Any]) -> dict[str, Any]:
        self._sync_research_artifacts()
        self._sync_core_artifacts()
        state = self._load()
        view = str(params.get("view", state["view"]))
        search = str(params.get("search", state["search"]))
        status_filter = str(params.get("status_filter", state["status_filter"]))
        kind_filter = str(params.get("kind_filter", state["kind_filter"]))
        storage_filter = str(params.get("storage_filter", "all"))  # or a location's id; the page does not keep it
        sort = str(params.get("sort", state["sort"]))
        page = int(params.get("page", state["page"]))
        page_size = int(params.get("page_size", state["page_size"]))
        if view not in {"literature", "memorive"} or sort not in {"updated_desc", "updated_asc", "name_asc", "name_desc"}:
            raise LibraryProductError("LIBRARY_LIST_AXIS_INVALID")
        if not 1 <= page <= 1000 or not 1 <= page_size <= 100:
            raise LibraryProductError("LIBRARY_PAGING_INVALID")
        term = search.strip().casefold()
        rows = []
        for row in self.cached_rows():
            if row["mode"] != view:
                continue
            public = self._public(row)
            status_group = ('complete' if public['status'] in {'complete','已完成','复核通过','REVIEWED'} else
                            'error' if public['status'] in {'error','异常','执行异常','FAILED'} else 'pending')
            if status_filter != "all" and public["status"] != status_filter and status_group != status_filter:
                continue
            kind_group = public.get('report_period') or ('conversation' if public['kind'] == '对话分析' else 'other')
            if kind_filter != "all" and public["kind"] != kind_filter and kind_group != kind_filter:
                continue
            if storage_filter not in {"all", (public.get("storage") or {"id": BUILT_IN})["id"]}:
                continue
            about = public.get("bibliography") or {}
            domain = " ".join(
                [str(public[key]) for key in ("artifact_id", "display_name", "kind", "status", "task", "relative_path")]
                + [str(public.get("short_name") or ""), str(about.get("title") or ""), " ".join(about.get("authors") or []),
                   str(about.get("doi") or "")]
            ).casefold()
            if term and term not in domain:
                continue
            rows.append(public)
        if sort.startswith("updated"):
            rows.sort(key=lambda row: (row["updated_at"], row["artifact_id"]), reverse=sort.endswith("desc"))
        else:
            rows.sort(key=lambda row: ((row.get("short_name") or row["display_name"]).casefold(), row["artifact_id"]),
                      reverse=sort.endswith("desc"))
        total = len(rows)
        start = (page - 1) * page_size
        selected = rows[start : start + page_size]
        return {
            "schema_version": "LibraryLibraryListProjection-v1",
            "view_snapshot_id": f"library-view-{_sha256_json([view, search, status_filter, kind_filter, storage_filter, sort, page, page_size])[:16].lower()}",
            "view": view,
            "search_sha256": hashlib.sha256(search.encode("utf-8")).hexdigest().upper(),
            "status_filter": status_filter,
            "kind_filter": kind_filter,
            "storage_filter": storage_filter,
            "sort": sort,
            "page": page,
            "page_size": page_size,
            "total_count": total,
            "rows": selected,
            "row_count": len(selected),
            "synthetic_only": self.include_synthetic_projection,
            "canonical_artifact_registry_actual_reads": 0,
            "status": "PASS",
        }

    @once_per_projection
    def _sync_research_artifacts(self) -> None:
        if self.research_artifact_provider is None:
            return
        rows = self.research_artifact_provider()
        with self._core_lock:
            for artifact_id in self._research_artifact_ids:
                self._rows_by_id.pop(artifact_id, None)
            self._research_artifact_ids = {row['artifact_id'] for row in rows}
            self._rows_by_id.update({row['artifact_id']: deepcopy(row) for row in rows})

    def _safe_view(self, artifact_id: str) -> dict[str, Any]:
        row = self._rows_by_id.get(artifact_id)
        if row is None:
            raise LibraryProductError("LIBRARY_ARTIFACT_NOT_FOUND")
        relative = str(row["relative_path"])
        rejection: str | None = None
        pure = PurePosixPath(relative.replace("\\", "/"))
        if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", relative) or relative.startswith(("//", "\\\\", "\\?\\", "\\.\\")):
            rejection = "URL_URI_UNC_OR_DEVICE_PATH_FORBIDDEN"
        elif pure.is_absolute() or any(part in {"", ".", ".."} for part in pure.parts):
            rejection = "ABSOLUTE_OR_TRAVERSAL_PATH_FORBIDDEN"
        elif Path(pure.name).suffix.casefold() not in SAFE_SUFFIXES:
            rejection = "UNSUPPORTED_OR_EXECUTABLE_SUFFIX"
        elif row["privacy_class"] != "PUBLIC_SAFE" or row["rights_status"] != "ALLOWED":
            rejection = "PRIVACY_OR_RIGHTS_BLOCKED"
        elif row["file_exists"] is not True:
            rejection = "SOURCE_FILE_MISSING_OR_MOVED"
        target = self.fixture_file_root.joinpath(*pure.parts)
        root = self.fixture_file_root.resolve()
        resolved = target.resolve(strict=False)
        if rejection is None and (not resolved.is_relative_to(root) or target.is_symlink()):
            rejection = "SYMLINK_OR_ROOT_ESCAPE_FORBIDDEN"
        if rejection is None and (not resolved.exists() or not resolved.is_file()):
            rejection = "SOURCE_FILE_NOT_REGULAR"
        self._metrics["safe_view_validations"] += 1
        return {
            "schema_version": "LibrarySecureOpenValidationReceipt-v1",
            "artifact_id": artifact_id,
            "stable_locator": row["stable_locator"],
            "relative_path_sha256": hashlib.sha256(relative.encode("utf-8")).hexdigest().upper(),
            "suffix": Path(pure.name).suffix.casefold(),
            "allowlist_match": rejection is None,
            "root_containment_verified": rejection is None,
            "regular_file_verified": rejection is None,
            "rights_verified": row["rights_status"] == "ALLOWED",
            "privacy_verified": row["privacy_class"] == "PUBLIC_SAFE",
            "launch_performed": False,
            "shell_invoked": False,
            "protocol_handler_invoked": False,
            "rejection_reason": rejection,
            "status": "PASS_VALIDATED_NOT_LAUNCHED" if rejection is None else "BLOCKED_FAIL_CLOSED",
        }

    @projection_request
    def call(self, method: str, params: Mapping[str, Any]) -> Any:
        if method not in LIBRARY_METHODS:
            raise LibraryProductError("LIBRARY_PRODUCT_METHOD_NOT_ALLOWLISTED")
        accepted = dict(params)
        self._sync_research_artifacts()
        if any(str(key).startswith("_") for key in accepted):
            raise LibraryProductError("LIBRARY_PRODUCT_PRIVATE_PARAM_FORBIDDEN")
        if not self.include_synthetic_projection:
            self._sync_core_artifacts()
        if method == "library.get_contract":
            self._require_keys(accepted, set())
            return self._contract()
        if method == "library.bootstrap":
            return self._bootstrap(accepted)
        if method == "library.list_artifacts":
            self._require_keys(accepted, set(), {"view", "search", "status_filter", "kind_filter", "storage_filter", "sort", "page", "page_size"})
            return self._list(accepted)
        if method == "library.get_artifact":
            self._require_keys(accepted, {"artifact_id"})
            return {"schema_version": "LibraryLibraryDetailProjection-v1", "artifact": self.get_artifact(str(accepted["artifact_id"])), "status": "PASS"}
        if method == "library.get_artifact_bindings":
            return self._get_artifact_bindings(accepted)
        if method == "library.get_lineage":
            self._require_keys(accepted, {"artifact_id"})
            row = self.get_artifact(str(accepted["artifact_id"]))
            return {"schema_version": "LibraryArtifactLineageProjection-v1", "artifact_id": row["artifact_id"], "lineage": row["lineage"], "orphan": not bool(row["lineage"]), "status": "PASS"}
        if method == "library.get_status_counts":
            self._require_keys(accepted, set(), {"view"})
            view = str(accepted.get("view", "literature"))
            rows = [row for row in self.cached_rows() if row["mode"] == view]
            counts: dict[str, int] = {}
            for row in rows:
                status = self._public(row)["status"]
                counts[status] = counts.get(status, 0) + 1
            return {"schema_version": "LibraryLibraryStatusCounts-v1", "view": view, "counts": counts, "total": len(rows), "status": "PASS"}
        if method == "library.set_view":
            self._require_keys(accepted, {"view"}, {"search", "status_filter", "kind_filter", "sort", "page", "page_size"})
            state = self._load()
            for key, value in accepted.items():
                state[key] = value
            self._validate_state(state)
            projection = self._list(accepted)
            self._save(state)
            return {"schema_version": "LibraryViewSnapshotChangedReceipt-v1", "view_snapshot_id": projection["view_snapshot_id"], "revision": state["revision"], "status": "PASS"}
        if method == "library.select":
            self._require_keys(accepted, {"artifact_id"})
            requested_id = str(accepted["artifact_id"])
            selected = self.get_artifact(requested_id)
            artifact_id = str(selected["artifact_id"])
            state = self._load()
            state["selected_artifact_id"] = artifact_id
            self._save(state)
            return {"schema_version": "LibraryArtifactBoundReceipt-v1", "artifact_id": artifact_id, "stable_locator": self._rows_by_id[artifact_id]["stable_locator"], "status": "PASS"}
        if method == "library.resolve_locator":
            return self._resolve_locator(accepted)
        if method == "library.validate_external_view":
            self._require_keys(accepted, {"artifact_id"})
            return self._safe_view(str(accepted["artifact_id"]))
        if method == "library.open_artifact":
            self._require_keys(accepted, {"artifact_id"})
            receipt = self._safe_view(str(accepted["artifact_id"]))
            self._metrics["safe_view_open_intents"] += 1
            state = self._load()
            state["open_receipts"].append({"artifact_id": receipt["artifact_id"], "status": receipt["status"], "launch_performed": False})
            state["open_receipts"] = state["open_receipts"][-16:]
            self._save(state)
            return {**receipt, "schema_version": "LibrarySecureOpenReceipt-v1", "open_intent_recorded": True, "launch_performed": False}
        if method == "library.confirm_refinement_review":
            self._require_keys(accepted, {"artifact_id"})
            return self._confirm_refinement_review(str(accepted["artifact_id"]))
        if method == "library.refinement_review":
            self._require_keys(accepted, {"draft_id"})
            return self._refinement_review(str(accepted["draft_id"]))
        if method == "library.edit_refinement_item":
            self._require_keys(accepted, {"artifact_id", "item", "edit"})
            return self._edit_refinement_item(str(accepted["artifact_id"]), accepted["item"], accepted["edit"])
        if method == "library.restore_refinement_edits":
            self._require_keys(accepted, {"artifact_id", "number"})
            return self._restore_refinement_edits(str(accepted["artifact_id"]), accepted["number"])
        if method == "library.refinement_edits_diff":
            self._require_keys(accepted, {"artifact_id", "from_number", "to_number"})
            return self._refinement_edits_diff(str(accepted["artifact_id"]), accepted["from_number"],
                                               accepted["to_number"])
        if method == "library.confirm_core_review":
            # expected_sha256: the version the person saw (paper_review.py confirm).
            self._require_keys(accepted, {"artifact_id"}, {"expected_sha256"})
            return self.paper_review.confirm(str(accepted["artifact_id"]), accepted.get("expected_sha256"))
        if method == "library.rename_paper":
            self._require_keys(accepted, {"artifact_id", "short_name"})
            return self.rename_paper(str(accepted["artifact_id"]), accepted["short_name"])
        if method in {"library.card_view", "library.card_source"}:
            # A paper's card as a person reads it, and its PDF for showing a page (card_reading.py).
            self._require_keys(accepted, {"artifact_id"})
            from memorive.documents.library import card_reading
            read = card_reading.view if method == "library.card_view" else card_reading.source
            return read(self, str(accepted["artifact_id"]))
        if method == "library.card_version_entry":
            # An entry of an older card version of the paper and its passages: what a note kept beside an entry the
            # card made again no longer has opens (card_reading.py version_entry).
            self._require_keys(accepted, {"artifact_id", "card_version_id", "entry_id"})
            from memorive.documents.library import card_reading
            return card_reading.version_entry(self, str(accepted["artifact_id"]), str(accepted["card_version_id"]),
                                              str(accepted["entry_id"]))
        if method in {"library.card_version_view", "library.open_card_version", "library.confirm_card_version"}:
            # A card version made from an Agent's card draft, and the person's review of it (agent_cards.py,
            # paper_review.py), apart from how it was admitted.
            self._require_keys(accepted, {"source_sha256", "card_version_id"},
                               {"expected_sha256"} if method == "library.confirm_card_version" else set())
            source, version = str(accepted["source_sha256"]), str(accepted["card_version_id"])
            if method == "library.card_version_view":
                from memorive.documents.library import agent_cards
                return agent_cards.view(self, source, version)
            if method == "library.open_card_version":
                return self.paper_review.open_card_version(source, version)
            return self.paper_review.confirm_card_version(source, version, accepted.get("expected_sha256"))
        if method == "library.refresh":
            # register_cards: False when a job's event re-reads the library (page_events.py); the person's refresh
            # registers the cards that wait (register_card_versions).
            self._require_keys(accepted, set(), {"register_cards"})
            if self.forget_core_files:
                self.forget_core_files()
            registered = self.register_card_versions() if accepted.get("register_cards", True) is not False else None
            return {"schema_version": "LibraryLibraryRefreshReceipt-v1", "catalog_count": len(self._rows_by_id), "canonical_artifact_registry_actual_reads": 0,
                    **({"card_versions": registered} if registered is not None else {}), "status": "PASS"}
        if method == "library.inject_fault":
            return self._inject_fault(accepted)
        if method == "library.restore":
            self._require_keys(accepted, set())
            state = self._load()
            return {"schema_version": "LibraryLibraryRestartRecoveryReceipt-v1", "revision": state["revision"], "selected_artifact_id": state["selected_artifact_id"], "stable_locator_replay": True, "canonical_artifact_registry_actual_reads": 0, "status": "PASS"}
        self._require_keys(accepted, set())
        return {
            "schema_version": "LibraryLibraryEffectMetrics-v1",
            **deepcopy(self._metrics),
            "synthetic_only": not bool(self._refinement_artifact_ids or self._core_artifact_ids or self._research_artifact_ids),
            "status": "PASS",
        }

    def _bootstrap(self, accepted: dict[str, Any]) -> Any:
        self._require_keys(accepted, set())
        if not self._service_ready():
            raise LibraryProductError("LIBRARY_SERVICE_HEALTH_CONTRACT_INVALID")
        literature = self._list({"view": "literature", "page": 1, "page_size": 100})
        memorive = self._list({"view": "memorive", "page": 1, "page_size": 100})
        records = literature["rows"] + memorive["rows"]
        return {
            "schema_version": "LibraryLibraryBootstrapProjection-v1",
            "records": records,
            "record_count": len(records),
            "catalog_count": len(self._rows_by_id),
            "binding_count": len(self._rows_by_id),
            "synthetic_only": not bool(self._refinement_artifact_ids or self._core_artifact_ids or self._research_artifact_ids),
            "canonical_artifact_registry_actual_reads": 0,
            "external_view_execution": "DISABLED_VALIDATE_ONLY",
            "status": "PASS",
        }

    def _get_artifact_bindings(self, accepted: dict[str, Any]) -> Any:
        self._require_keys(accepted, set(), {"artifact_id"})
        artifact_id = accepted.get("artifact_id")
        rows = [row for row in self.cached_rows() if artifact_id is None or row["artifact_id"] == artifact_id]
        return {
            "schema_version": "LibraryArtifactBindingProjection-v1",
            "bindings": [
                {
                    "artifact_id": row["artifact_id"],
                    "view_snapshot_id": row["view_snapshot_id"],
                    "stable_locator": row["stable_locator"],
                    "lineage": deepcopy(row["lineage"]),
                    "rights_status": row["rights_status"],
                }
                for row in rows
            ],
            "binding_count": len(rows),
            "canonical_artifact_registry_actual_reads": 0,
            "status": "PASS",
        }

    def _resolve_locator(self, accepted: dict[str, Any]) -> Any:
        self._require_keys(accepted, {"stable_locator"})
        locator = str(accepted["stable_locator"])
        prefix = "memorive://artifact/"
        if not locator.startswith(prefix):
            raise LibraryProductError("LIBRARY_LOCATOR_INVALID")
        requested_id = locator[len(prefix) :]
        selected = self.get_artifact(requested_id)
        artifact_id = str(selected["artifact_id"])
        locator = str(selected["stable_locator"])
        state = self._load()
        state["locator_history"].append({"stable_locator": locator, "artifact_id": artifact_id})
        state["locator_history"] = state["locator_history"][-16:]
        self._save(state)
        return {"schema_version": "LibraryLocatorResolutionReceipt-v1", "stable_locator": locator, "artifact_id": artifact_id, "view":selected["mode"], "route": "library", "fuzzy_match_attempted": False, "canonical_artifact_registry_actual_reads": 0, "status": "PASS"}

    def _inject_fault(self, accepted: dict[str, Any]) -> Any:
        self._require_keys(accepted, {"fault"})
        fault = str(accepted["fault"])
        classifications = {
            "duplicate_display_name": "IDENTITIES_REMAIN_DISTINCT_BY_ARTIFACT_ID",
            "path_changed": "STABLE_LOCATOR_PRESERVED_SOURCE_PATH_STALE",
            "orphan_lineage": "ORPHAN_VISIBLE_FAIL_CLOSED_NO_FUZZY_BIND",
            "rights_blocked": "SAFE_EXTERNAL_VIEW_BLOCKED",
            "large_directory": "PAGED_SYNTHETIC_PROJECTION_ONLY",
            "missing": "MISSING_VISIBLE_NO_OPEN",
            "stale": "STALE_VISIBLE_REFRESH_ZERO_CANONICAL_ACCESS",
            "unsupported": "UNSUPPORTED_SUFFIX_BLOCKED",
        }
        if fault not in classifications:
            raise LibraryProductError("LIBRARY_FAULT_UNKNOWN")
        return {
            "schema_version": "LibraryLibraryFaultReceipt-v1",
            "fault": fault,
            "classification": classifications[fault],
            "canonical_artifact_registry_actual_reads": 0,
            "launch_performed": False,
            "restricted_effects": 0,
            "status": "PASS",
        }


__all__ = ["LIBRARY_METHODS", "SAFE_SUFFIXES", "LibraryProductError", "LibraryProductController"]
