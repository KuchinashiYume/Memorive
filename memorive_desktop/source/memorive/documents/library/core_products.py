"""Finished document jobs as library rows. ProductApi builds one CoreProducts; LibraryProductController
lists rows() and research's periodic reports read job_rows(). A job whose files cannot be shown gets
one row saying so (library/core-unavailable). Content is checked against the job's record when it is
opened, not when listed; a listing opens no product file, only the job's own records of how its checks ran
(documents/workflow/outcome.py). What is known of a job is kept until its version changes, since the library
page asks for all rows on every click. A paper in a storage location that cannot be reached keeps
its rows. An analysis asked of a card (documents/workflow/card_analysis.py) is a job of its own: its rows
show the paper's original as the card's task shows it and say which card they were made from
(row card_analysis); the library hangs them under that paper (product_controller.py).
"""
from __future__ import annotations

from copy import deepcopy
import functools
import hashlib
import importlib
import json
from pathlib import Path
import re
import stat
from typing import Any, Callable, Mapping, NamedTuple

from memorive.platform.folders import BUILT_IN, MaterialPlaces, product_relative
from memorive.platform.clock import utc_now
from memorive.documents.workflow.contracts import expected_products
from memorive.documents.workflow.outcome import task_outcome
from memorive.platform.language.text import choose


_REVIEW_PREFIXES = ("core-data-review-", "core-logic-review-")
# COMPATIBILITY (兼容): jobs of earlier versions kept their products in one folder per step;
# memorive/platform/folders/migration.py projects them into a paper folder.
_STEP_FOLDERS = frozenset({"analysis", "card", "context", "document", "review", "verification"})
# Row names after the paper's title, in the interface language when the library is listed.
_KIND_NAMES = {
    "CORE_DATA_REVIEW": ("数据分析摘要", "Data review summary", "データ確認の要約"),
    "CORE_LOGIC_REVIEW": ("逻辑分析报告", "Logic review report", "論理確認レポート"),
    "CORE_DATA_REVIEW_RECORD": ("数据核查记录", "Data review record", "データ確認の記録"),
    "CORE_LOGIC_REVIEW_RECORD": ("逻辑核查记录", "Logic review record", "論理確認の記録"),
    "CORE_SOURCE_DOCUMENT": ("原始文献", "Original paper", "元の文献"),
    "CORE_RAW_DOCUMENT": ("原始转换文档", "Converted document", "変換した文書"),
    "CORE_CLEAN_DOCUMENT": ("清洗文档", "Cleaned document", "整えた文書"),
    "CORE_CHUNKS": ("Chunks",) * 3,
    "CORE_CARD": ("Card",) * 3,
    "CORE_CONTEXT_PACK": ("Context Pack",) * 3,
    "CORE_ANALYSIS": ("Analysis",) * 3,
    "CORE_JUDGMENT_REVIEW": ("判断类异源校对", "Analysis check", "分析の確認"),
    "CORE_HUMAN_REVIEW": ("人工最终复核包", "Final human review pack", "人による最終確認パック"),
    "CORE_FOLDER_MANIFEST": ("文件夹清单", "Folder list", "フォルダー一覧"),
}


class _Job(NamedTuple):
    """What is kept of a document job."""

    version: Any  # of the job when it was read
    row: Mapping[str, Any] | None  # its row in job_rows(); None: it has delivered nothing
    bindings: list  # its products: artifact_id, locator, sha256
    input_locator: str  # of its file in the inbox
    source_sha256: str  # of its source document, as the job's input has it
    held_elsewhere: Mapping[str, Any] | None = None  # its original stays in Zotero or Obsidian (storage/external.py)
    outcome: Mapping[str, Any] | None = None  # its plan and checks (documents/workflow/outcome.py)
    expected: tuple = ()  # the products a delivered job of its plan has
    # An analysis asked of a card: its frozen input (resolved_task_input.card_analysis) and, once delivered, the
    # version it recorded (worker_result.json, metrics.analysis_versions).
    card_analysis: Mapping[str, Any] | None = None
    analysis_version: Mapping[str, Any] | None = None


class _Files(NamedTuple):
    """The files of a job as the library shows them."""

    root: Path  # the folder of the products
    products: list  # (artifact id, file, sha256, size), in the job's order
    source: Path | None  # the source document
    source_root: Path | None
    source_sha256: str
    source_error: str | None  # why there is no source document
    source_looked_for: Path | None
    held_by: str | None = None  # the app that keeps the original, for one memo keeps no copy of
    held_state: str | None = None  # present, missing or changed (storage/external.py)
    held: Mapping[str, Any] | None = None  # the record of where it is (held_elsewhere)
    missing: tuple = ()  # (artifact id, BINDING_MISSING or FILE_MISSING) of products that are not there
    checked_at: str | None = None  # when the files were looked for


class CoreProducts:
    """The library rows of document jobs. service is the settings service; profile_path resolves a
    profile folder; state_dir is the app's state folder; write_json_file and is_reparse_point are
    ProductApi's file helpers."""

    def __init__(self, *, service: Any, profile_path: Callable[[str], Path], state_dir: Path,
                 write_json_file: Callable[[Path, dict], None], is_reparse_point: Callable[[Path], bool],
                 language: Callable[[], str] = lambda: "zh-CN"):
        self.service = service
        self.language = language  # the interface language, asked when the rows are made
        self.profile_path = profile_path
        self.places = MaterialPlaces(profile_path)
        self.state_dir = state_dir
        self.write_json_file = write_json_file
        self.is_reparse_point = is_reparse_point
        self._jobs: dict[str, _Job] = {}
        self._files: dict[str, tuple[Any, Path, _Files]] = {}  # job id: version, products folder, files
        self._reviews: Any = None
        self._reports: dict[str, dict[str, Any]] = {}  # published review reports, which do not change

    def forget_files(self) -> None:
        """The next listing looks for every job's files again (the library page's refresh)."""
        self._files.clear()

    def rows(self, job_id: str | None = None) -> list[dict[str, Any]]:
        """Each job on its own, so one old defect cannot fail the whole page."""

        rows: list[dict[str, Any]] = []
        review_states = functools.cache(lambda: {state["job_id"]: state for state in self._reviews.states()})
        try:
            language = self.language()
        except (OSError, RuntimeError, ValueError, KeyError):
            language = "zh-CN"   # the names of the rows only
        for job in self._delivered(job_id):
            try:
                rows.extend(self._rows_of(job, review_states, language))
            except (OSError, RuntimeError, ValueError) as error:
                row = self.unavailable_row(job.row, error)
                if job.card_analysis is not None:
                    # Still an analysis of the paper's card, which never takes the paper row's place.
                    row["card_analysis"] = self._asked_of(job)
                rows.append(row)
        return rows

    def failed_job_rows(self) -> list[dict[str, Any]]:
        """Document processing jobs that ended without a result (failed, or blocked before they started),
        for the 失败 category of the periodic reports (research/reports/periodic.py)."""
        projection = self.service.call("list_jobs", {})
        rows = []
        for status in projection.get("jobs", []) if isinstance(projection, Mapping) else []:
            state = str(status.get("job_control_state") or "").upper() if isinstance(status, Mapping) else ""
            if status.get("job_type") == "memorive-core" and state in {"FAILED", "BLOCKED_BEFORE_START"}:
                job = self.service.call("get_job", {"job_id": status["job_id"]})
                resolved = job.get("snapshots", {}).get("resolved_task_input", {}).get("content", {})
                source = (resolved.get("content_sha256") if isinstance(resolved, Mapping) else None) or job.get("source_sha256")
                rows.append({"job_id": str(status["job_id"]), "control_state": state,
                             "display_name": str(status.get("display_name") or status["job_id"])[:180],
                             "source_sha256": str(source or "").upper(), "updated_at": status.get("updated_at")})
        return rows

    def job_rows(self, only_job_id: str | None = None) -> list[dict[str, Any]]:
        """The library is a durable index, so it lists the service's jobs itself rather than following Current
        Task's short retention of finished cards.
        """

        return [dict(job.row) for job in self._delivered(only_job_id)]

    def _delivered(self, only_job_id: str | None = None) -> list[_Job]:
        """The jobs that delivered something (every one, or only only_job_id), the newest first."""

        projection = self.service.call("list_jobs", {})
        source = projection.get("jobs", []) if isinstance(projection, Mapping) else []
        if not isinstance(source, list):
            raise RuntimeError("Core_LIBRARY_JOB_LIST_INVALID")
        jobs: list[_Job] = []
        for status in source:
            if not isinstance(status, Mapping) or status.get("job_type") != "memorive-core":
                continue
            job_id = str(status.get("job_id") or "")
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,191}", job_id):
                raise RuntimeError("Core_JOB_ID_INVALID")
            if only_job_id is not None and job_id != only_job_id:
                continue
            version = status.get("observed_version")
            job = self._jobs.get(job_id)
            if job is None or version is None or job.version != version:
                job = self._jobs[job_id] = self._read_job(job_id, status)
            if job.row is not None:
                jobs.append(job)
        jobs.sort(
            key=lambda job: (
                str(job.row.get("updated_at") or ""),
                str(job.row.get("job_id") or ""),
            ),
            reverse=True,
        )
        return jobs

    def _read_job(self, job_id: str, status: Mapping[str, Any]) -> _Job:
        job = self.service.call("get_job", {"job_id": job_id})
        bindings = job.get("artifact_bindings") or []
        resolved = (
            job.get("snapshots", {})
            .get("resolved_task_input", {})
            .get("content", {})
        )
        if not isinstance(resolved, Mapping):
            resolved = {}
        nothing = _Job(status.get("observed_version"), None, [], "", "")
        if not isinstance(bindings, list) or not bindings:
            return nothing
        bindings = [dict(binding) for binding in bindings if isinstance(binding, Mapping)]
        completed = str(job.get("control_state") or "").upper() == "SUCCEEDED"
        has_review = any(
            str(binding.get("artifact_id") or "").startswith(_REVIEW_PREFIXES) for binding in bindings
        )
        if not completed and not has_review:
            return nothing
        # An E2 report is independently published. Incomplete jobs expose
        # only those immutable reports, never legacy partial folder output.
        row = {
            "job_id": job_id,
            "attempt_id": str(job.get("attempt_id") or status.get("attempt_id") or ""),
            "control_state": str(
                job.get("control_state")
                or status.get("job_control_state")
                or "UNKNOWN"
            ).upper(),
            "display_name": str(
                resolved.get("display_name")
                or status.get("display_name")
                or job_id
            )[:180],
            "source_sha256": str(
                resolved.get("content_sha256")
                or job.get("source_sha256")
                or ""
            ).upper(),
            "created_at": job.get("created_at") or status.get("created_at"),
            "updated_at": job.get("updated_at") or status.get("updated_at"),
            "artifact_count": len(bindings),
            "context_pack": None,
            "review_only": not completed,
            "raw_private_content_included": False,
        }
        outcome = task_outcome(job, self.places.job(job_id))
        try:
            expected = expected_products(job["snapshots"]["workflow_definition"]["content"],
                                         held_elsewhere=bool(resolved.get("held_elsewhere"))) if completed else ()
        except (KeyError, TypeError, ValueError):
            expected = ()   # a definition this version cannot read: only its bound files are shown
        asked = resolved.get("card_analysis") if isinstance(resolved.get("card_analysis"), Mapping) else None
        # Its version record comes with the outcome, from the one reading of the job's delivery record.
        version = outcome.get("analysis_version")
        return _Job(status.get("observed_version"), row, bindings,
                    str(resolved.get("bound_locator") or "").replace("\\", "/"), row["source_sha256"],
                    resolved.get("held_elsewhere"), outcome, tuple(expected), deepcopy(dict(asked)) if asked else None,
                    deepcopy(dict(version)) if isinstance(version, Mapping) else None)

    def _files_of(self, job: _Job) -> _Files:
        """The files of a job. They are looked for again when the job changed, its products are in another place, or
        its source document was missing."""

        job_id = job.row["job_id"]
        products = self.places.products(job_id)
        known = self._files.get(job_id)
        if known is not None and job.version is not None and known[:2] == (job.version, products):
            return known[2]
        if self.places.offline(job_id):
            return self._recorded_files(job, products)
        files = self._find_files(job, products.resolve(strict=False))
        # A missing source or product is looked for again on the next listing, so a restored file comes back. An
        # analysis asked of a card shows the original as its card's task shows it now: never kept.
        if files.source_error is None and files.held is None and not files.missing and job.card_analysis is None:
            self._files[job_id] = (job.version, products, files)
        return files

    def _recorded_files(self, job: _Job, products: Path) -> _Files:
        """The files of a job as it recorded them, without looking for them."""

        files, original = [], None
        for binding in job.bindings:
            artifact_id = str(binding.get("artifact_id") or "")
            relative = product_relative(job.row["job_id"], str(binding.get("locator") or ""))
            if relative is None:
                raise RuntimeError("Core_LIBRARY_ARTIFACT_LOCATOR_INVALID")
            file = products / relative
            files.append((artifact_id, file, str(binding.get("sha256") or "").upper(), 0))
            if artifact_id == "core-source-document":
                original = file
        return _Files(products, files, original, products, job.source_sha256,
                      None if original else "STORAGE_LOCATION_OFFLINE", None)

    def _find_files(self, job: _Job, products: Path) -> _Files:
        job_id = job.row["job_id"]
        review_only = job.row["review_only"]
        root = products.resolve(strict=True)
        found, missing = [], []
        for binding in job.bindings:
            artifact_id = str(binding.get("artifact_id") or "")
            if review_only and not artifact_id.startswith(_REVIEW_PREFIXES) and artifact_id != "core-source-document":
                continue
            try:
                found.append((artifact_id, *self._bound_file(job_id, binding, products, root)))
            except FileNotFoundError:
                # Deleted on disk: the job's other files still show. A missing original is the source fields' to say.
                if artifact_id != "core-source-document":
                    missing.append((artifact_id, "FILE_MISSING"))
        bound = {str(binding.get("artifact_id") or "") for binding in job.bindings}
        missing.extend((artifact_id, "BINDING_MISSING") for artifact_id in job.expected
                       if artifact_id not in bound and artifact_id != "core-source-document")
        checked_at = utc_now()
        if job.card_analysis is not None:
            return self._card_analysis_files(job, root, found, tuple(missing), checked_at)

        originals = [row for row in found if row[0] == "core-source-document"]
        if len(originals) > 1:
            raise RuntimeError("Core_LIBRARY_SOURCE_CARDINALITY_INVALID")
        # A job of this version has a folder manifest, and its original among its products: its input need
        # not be in the inbox any more.
        current = any(row[0] == "core-folder-manifest" for row in found)
        in_inbox, source_missing, looked_for = None, None, None
        # An original held in Zotero or Obsidian is read where it is: present, or the products' text alone is left.
        held, held_state = (job.held_elsewhere if not originals else None), None
        if held:
            from memorive.documents.storage import external
            held_state, held_path = external.where(held)
            if held_state != external.PRESENT:
                source_missing, looked_for = "Core_LIBRARY_SOURCE_HELD_ELSEWHERE_" + held_state.upper(), held_path
        elif not originals or not (current or review_only):
            in_inbox, source_missing, looked_for = self._original_in_inbox(job)
        projection = None
        if not review_only and not current and found and (
            in_inbox is not None
            or any(relative.split("/", 1)[0] in _STEP_FOLDERS for _id, _file, _sha, relative in found)
        ):
            projection = self._projection(job, products, found, in_inbox)

        source, source_root, source_sha256 = None, root, ""
        if projection is not None and projection.get("source_document") is not None:
            shown = projection["canonical_path_by_artifact_id"].get("core-source-document")
            source_sha256 = str(projection["source_document"].get("sha256") or "").upper()
            source = Path(shown).resolve(strict=True) if shown else None
        # Canonical jobs already carry the original PDF as an artifact. Bind every product to that PDF,
        # never to a display title or to its own (different) artifact hash.
        if source is None and originals:
            _id, source, source_sha256, _relative = originals[0]
            if job.source_sha256 and job.source_sha256 != source_sha256:
                raise RuntimeError("Core_LIBRARY_SOURCE_HASH_MISMATCH")
        if source is None and review_only and in_inbox is not None:
            source, source_sha256 = Path(in_inbox["private_path"]), in_inbox["sha256"]
            source_root = Path(in_inbox["source_root"])
        if source is None and held_state == "present":
            source, source_sha256 = held_path, str(held["sha256"]).upper()
            source_root = source.parent

        shown_by_id = (projection or {}).get("canonical_path_by_artifact_id", {})
        shown_files = []
        for artifact_id, file, sha256, _relative in found:
            if artifact_id in shown_by_id:
                file = Path(shown_by_id[artifact_id]).resolve(strict=True)
            shown_files.append((artifact_id, file, sha256, file.stat().st_size))
        return _Files(root, shown_files, source, source_root, source_sha256, source_missing, looked_for,
                      held.get("held_by") if held else None, held_state, held, tuple(missing), checked_at)

    def _card_analysis_files(self, job: _Job, root: Path, found: list, missing: tuple, checked_at: str) -> _Files:
        """The files of an analysis asked of a card: its own products, and the paper's original as the card's task
        shows it. Never looked for in the inbox or in an earlier layout: such a task keeps no input file."""
        shown = [(artifact_id, file, sha256, file.stat().st_size) for artifact_id, file, sha256, _relative in found]
        card_task = next(iter(self._delivered(str(job.card_analysis["card_ref"]["job_id"]))), None)
        if card_task is None:
            return _Files(root, shown, None, None, job.source_sha256, "Core_LIBRARY_CARD_TASK_UNAVAILABLE", None,
                          missing=missing, checked_at=checked_at)
        try:
            card = self._files_of(card_task)
        except (OSError, RuntimeError, ValueError) as error:
            # The card's task cannot be shown (its products are gone, say): this task's own files still are.
            return _Files(root, shown, None, None, job.source_sha256, self.projection_error_code(error), None,
                          missing=missing, checked_at=checked_at)
        # A card task whose products are gone may name no reason for its missing original; the rows of this task
        # still need one, or they would not be grouped under the paper.
        error = card.source_error or (None if card.source is not None else "Core_LIBRARY_CARD_SOURCE_UNAVAILABLE")
        return _Files(root, shown, card.source, card.source_root, card.source_sha256, error,
                      card.source_looked_for, card.held_by, card.held_state, card.held, missing, checked_at)

    def _bound_file(self, job_id: str, binding: Mapping[str, Any], products: Path, root: Path) -> tuple[Path, str, str]:
        """The file a binding names, its recorded sha256, and its path below the products."""

        relative = product_relative(job_id, str(binding.get("locator") or ""))
        if relative is None:
            raise RuntimeError("Core_LIBRARY_ARTIFACT_LOCATOR_INVALID")
        relative = relative.replace("\\", "/")
        parts = relative.split("/")
        if (
            not relative
            or relative.startswith("/")
            or any(part in {"", ".", ".."} for part in parts)
            or any(":" in part for part in parts)
        ):
            raise RuntimeError("Core_LIBRARY_ARTIFACT_RELATIVE_PATH_INVALID")
        target = products.joinpath(*parts).resolve(strict=True)
        if (
            not target.is_relative_to(root)
            or not target.is_file()
            or target.is_symlink()
            or self.is_reparse_point(target)
        ):
            raise RuntimeError("Core_LIBRARY_ARTIFACT_PATH_INVALID")
        sha256 = str(binding.get("sha256") or "").upper()
        if not re.fullmatch(r"[A-F0-9]{64}", sha256):
            raise RuntimeError("Core_LIBRARY_ARTIFACT_HASH_MISMATCH")
        return target, sha256, relative

    def _original_in_inbox(self, job: _Job) -> tuple[dict[str, str] | None, str | None, Path | None]:
        """The inbox's copy of the document a job was made from, or why it cannot be used; and where it was looked for."""
        from memorive.documents.inbox.contracts import IMPORTABLE_EXTENSIONS

        locator, sha256 = job.input_locator, job.source_sha256
        if not locator and not sha256:
            return None, None, None
        parts = locator.split("/")
        if (
            not locator
            or locator.startswith("/")
            or any(part in {"", ".", ".."} or ":" in part for part in parts)
            or re.fullmatch(r"[A-F0-9]{64}", sha256) is None
        ):
            return None, "Core_LIBRARY_SOURCE_BINDING_INVALID", None
        inbox = self.profile_path("INBOX").resolve(strict=True)
        candidate = inbox.joinpath(*parts)
        try:
            attributes = candidate.lstat()
            target = candidate.resolve(strict=True)
        except OSError as error:
            code = ("Core_LIBRARY_LEGACY_PATH_UNAVAILABLE" if getattr(error, "winerror", None) in {206, 3}
                    else "Core_LIBRARY_SOURCE_UNAVAILABLE")
            return None, code, candidate
        reparse_mask = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
        if (
            candidate.is_symlink()
            or bool(getattr(attributes, "st_file_attributes", 0) & reparse_mask)
            or not target.is_relative_to(inbox)
            or not target.is_file()
            or target.suffix.casefold() not in (IMPORTABLE_EXTENSIONS if job.row["review_only"] else {".pdf"})
        ):
            return None, "Core_LIBRARY_SOURCE_PATH_INVALID", candidate
        if hashlib.sha256(target.read_bytes()).hexdigest().upper() != sha256:
            return None, "Core_LIBRARY_SOURCE_HASH_MISMATCH", candidate
        return {"source_root": str(inbox), "private_path": str(target), "sha256": sha256}, None, candidate

    def _projection(self, job: _Job, products: Path, found: list, in_inbox: dict[str, str] | None) -> dict[str, Any]:
        """A paper folder for a job of an earlier version, which has none."""

        job_id = job.row["job_id"]
        summary: dict[str, Any] = {}
        summary_path = self.places.job(job_id) / "core_execution_summary.json"
        if summary_path.is_file() and not summary_path.is_symlink():
            try:
                parsed = json.loads(summary_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as error:
                raise RuntimeError("Core_FOLDER_PROJECTION_SUMMARY_INVALID") from error
            if isinstance(parsed, dict):
                summary = parsed
        folder_module = importlib.import_module("memorive.platform.folders")
        return folder_module.ensure_legacy_core_projection(
            artifact_root=products,
            job_id=job_id,
            paper_id=str(summary.get("paper_id") or ""),
            title=str(job.row["display_name"]),
            source_sha256=job.source_sha256 or None,
            source_document=in_inbox,
            bindings=[
                {"artifact_id": artifact_id, "relative_path": relative, "sha256": sha256}
                for artifact_id, _file, sha256, relative in found
                # Data and logic review reports are published on their own and never rewrite the finished folder
                # manifest.
                if not artifact_id.startswith((*_REVIEW_PREFIXES, "core-structure-"))
            ],
        )

    def _rows_of(self, job: _Job, review_states: Callable[[], dict], language: str = "zh-CN") -> list[dict[str, Any]]:
        core_job = job.row
        job_id = core_job["job_id"]
        review_only = core_job["review_only"]
        files = self._files_of(job)
        rows: list[dict[str, Any]] = []
        for source_artifact_id, file, sha256, size in files.products:
            if review_only and not source_artifact_id.startswith(_REVIEW_PREFIXES):
                continue
            # Page structure files are reviewed through the structure dialog.
            if source_artifact_id.startswith('core-structure-'):
                continue
            artifact_kind = source_artifact_id.replace("core-", "Core_").replace("-", "_").upper()
            review_kind, review_meta = self._review_meta(source_artifact_id, review_states)
            if review_kind is not None:
                if review_meta is None:
                    continue  # not published yet
                artifact_kind = review_kind
            display_name = choose(language, *_KIND_NAMES[artifact_kind]) if artifact_kind in _KIND_NAMES else source_artifact_id or file.stem
            rows.append(
                {
                    "artifact_id": "core-product-" + hashlib.sha256(
                        f"{job_id}\0{source_artifact_id}".encode("utf-8")
                    ).hexdigest()[:24],
                    "source_artifact_id": source_artifact_id,
                    "literature_review": review_meta,
                    "partial_result": review_only,
                    "source_task_state": core_job["control_state"],
                    "artifact_kind": artifact_kind,
                    "job_id": job_id,
                    "display_name": f"{core_job['display_name']} · {display_name}",
                    "kind": display_name,
                    "content_sha256": sha256,
                    "relative_path": f"core/{job_id}/{file.relative_to(files.root).as_posix()}",
                    "private_path": str(file),
                    "artifact_root": str(files.root),
                    "updated_at": core_job.get("updated_at") or core_job.get("created_at"),
                    "size_bytes": size,
                    "context_pack": (
                        deepcopy(core_job.get("context_pack"))
                        if source_artifact_id == "core-context-pack"
                        and isinstance(core_job.get("context_pack"), Mapping)
                        else None
                    ),
                    "raw_private_content_included": False,
                }
            )
        product_files = [
            {
                "artifact_id": row["artifact_id"],
                "kind": row["kind"],
                "file_name": Path(row["private_path"]).name,
            }
            for row in rows
        ]
        if not rows and files.missing:
            raise FileNotFoundError("every product of the job is missing")   # shown as one unavailable row
        outcome = job.outcome or {}
        processing = {
            "plan": deepcopy(outcome.get("plan")),
            "analysis_disposition": outcome.get("analysis_disposition"),
            "checks": deepcopy(outcome.get("checks") or {}),
            "missing_products": [
                {"artifact_id": artifact_id, "reason": reason,
                 "kind": choose(language, *_KIND_NAMES.get(artifact_id.replace("-", "_").upper(), (artifact_id,) * 3))}
                for artifact_id, reason in files.missing],
            "products_checked_at": files.checked_at,
        }
        source = self._source_fields(job, files)
        location = self.places.storage.of_job(job_id)
        storage = {"id": BUILT_IN, "name": "", "path": "", "online": True} if location is None else {
            "id": location.id, "name": location.name, "path": str(location.path),
            "online": self.places.storage.online(location)}
        asked = self._asked_of(job) if job.card_analysis is not None else None
        for row in rows:
            row.update(source)
            row["storage"] = dict(storage)
            row["product_files"] = deepcopy(product_files)
            row["processing"] = deepcopy(processing)
            if asked is not None:
                row["card_analysis"] = deepcopy(asked)
        return rows

    @staticmethod
    def _asked_of(job: _Job) -> dict[str, Any]:
        """What every row of an analysis asked of a card carries, from its frozen input (card_analysis.py): which card
        it was made from, what was asked and, once delivered, what was read."""
        return {"based_on_card": deepcopy(job.card_analysis["card_ref"]),
                "user_question": job.card_analysis["user_question"],
                "question_origin": job.card_analysis["question_origin"],
                "version": deepcopy(job.analysis_version)}

    def _review_meta(
        self, artifact_id: str, review_states: Callable[[], dict]
    ) -> tuple[str | None, dict[str, Any] | None]:
        """The kind and state of a review report; the state is None while the report is not published.
        (None, None) for another product."""

        for prefix, kind in (('core-data-review-record-', 'CORE_DATA_REVIEW_RECORD'),
                             ('core-logic-review-record-', 'CORE_LOGIC_REVIEW_RECORD'),
                             ('core-data-review-', 'CORE_DATA_REVIEW'), ('core-logic-review-', 'CORE_LOGIC_REVIEW')):
            if artifact_id.startswith(prefix):
                if self._reviews is None:
                    from memorive.documents.data_review.store import ReviewStore
                    self._reviews = ReviewStore(self.places.jobs)
                report_id = artifact_id[len(prefix):]
                report = self._reports.get(report_id)
                if report is None:
                    try:
                        published = self._reviews.report(report_id)
                    except ValueError as error:
                        if str(error) == "REVIEW_REPORT_NOT_PUBLISHED":
                            return kind, None
                        raise
                    report = self._reports[report_id] = {k: published.get(k) for k in (
                        'report_id', 'kind', 'status', 'color', 'scope', 'report_sha256', 'source_id', 'data_report_id')}
                meta = {k: report[k] for k in ('report_id', 'kind', 'status', 'color', 'scope', 'report_sha256')}
                state = review_states().get(report["source_id"])
                meta.update(self._reviews.source_status(report, state), derived_opinion=True, raw_evidence_eligible=False)
                return kind, meta
        return None, None

    def _source_fields(self, job: _Job, files: _Files) -> dict[str, Any]:
        held = ({"source_held_by": files.held_by, "source_state": files.held_state, "source_held": dict(files.held or {})}
                if files.held_by else {})
        if files.source is not None:
            return {
                "source_file_name": files.source.name,
                "source_private_path": str(files.source),
                "source_root": str(files.source_root),
                "source_content_sha256": files.source_sha256,
                "source_file_exists": True,
                **held,
            }
        if files.source_error is None:
            return {}
        inbox = self.profile_path("INBOX").resolve(strict=False)
        missing = files.source_looked_for or (inbox / "bound" / "source-unavailable.pdf")
        sha256 = job.source_sha256
        if re.fullmatch(r"[A-F0-9]{64}", sha256) is None:
            sha256 = hashlib.sha256(f"unavailable\0{job.row['job_id']}".encode("utf-8")).hexdigest().upper()
        return {
            "source_file_name": missing.name,
            "source_private_path": str(missing),
            "source_root": str(inbox),
            "source_content_sha256": sha256,
            "source_file_exists": False,
            "source_error_code": files.source_error,
            "projection_status": "SOURCE_UNAVAILABLE",
            **held,  # missing: only memo's text of the paper is left; changed: the app's file is another version now
        }

    def unavailable_row(
        self, core_job: Mapping[str, Any], error: BaseException
    ) -> dict[str, Any]:
        """A row for a job whose files cannot be shown, safe to display; the job is not hidden."""

        job_id = str(core_job.get("job_id") or "")
        error_code = self.projection_error_code(error)
        root = (self.state_dir / "library" / "core-unavailable").resolve(strict=False)
        root.mkdir(parents=True, exist_ok=True)
        identity = hashlib.sha256(f"{job_id}\0{error_code}".encode("utf-8")).hexdigest()[:24]
        artifact_id = "core-product-" + identity
        target = root / f"{identity}.json"
        payload = {
            "schema_version": "MemoriveCoreUnavailableProjection-v1",
            "status": "SOURCE_UNAVAILABLE",
            "error_code": error_code,
            "job_id": job_id,
            "provider": "core_artifact_provider",
            "skipped_record_and_continued": True,
            "raw_private_content_included": False,
        }
        self.write_json_file(target, payload)
        content_sha256 = hashlib.sha256(target.read_bytes()).hexdigest().upper()
        source_sha256 = str(core_job.get("source_sha256") or "").upper()
        if re.fullmatch(r"[A-F0-9]{64}", source_sha256) is None:
            source_sha256 = hashlib.sha256(f"unavailable\0{job_id}".encode("utf-8")).hexdigest().upper()
        return {
            "artifact_id": artifact_id,
            "source_artifact_id": "core-unavailable",
            "artifact_kind": "Core_UNAVAILABLE",
            "job_id": job_id,
            "display_name": f"{str(core_job.get('display_name') or job_id)} · 源文件不可用",
            "kind": "源文件不可用",
            "content_sha256": content_sha256,
            "relative_path": f"core-unavailable/{target.name}",
            "private_path": str(target),
            "artifact_root": str(root),
            "updated_at": core_job.get("updated_at") or core_job.get("created_at"),
            "size_bytes": target.stat().st_size,
            "source_file_name": "source-unavailable.pdf",
            "source_private_path": str(root / "source-unavailable.pdf"),
            "source_root": str(root),
            "source_content_sha256": source_sha256,
            "source_file_exists": False,
            "source_error_code": error_code,
            "projection_status": "SOURCE_UNAVAILABLE",
            "product_files": [
                {"artifact_id": artifact_id, "kind": "源文件不可用", "file_name": target.name}
            ],
            "raw_private_content_included": False,
        }

    @staticmethod
    def projection_error_code(error: BaseException) -> str:
        if isinstance(error, OSError) and getattr(error, "winerror", None) in {206, 3}:
            return "Core_LIBRARY_LEGACY_PATH_UNAVAILABLE"
        value = str(error).strip()
        if re.fullmatch(r"[A-Z][A-Z0-9_]{2,119}", value):
            return value
        return "Core_LIBRARY_" + type(error).__name__.upper()
