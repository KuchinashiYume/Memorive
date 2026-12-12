"""InboxController: importing a file: the path check, a copy into the app's custody, the
inbox row and the dispatch intent that starts its processing job.
"""
from __future__ import annotations

import hashlib
import logging
import os
from pathlib import Path
import re
import shutil
import threading
from functools import wraps
from typing import Any, Mapping, Sequence

from memorive.documents.inbox.import_binding import FileImportBinder
from memorive.documents.storage.files import remove_file
from memorive.platform.windows_paths import windows_io_path

from memorive.documents.inbox.contracts import (
    BatchPlanChanged,
    CONTRACT_REVISION,
    DISPLAY_STATES,
    InboxError,
    InboxItemUnavailable,
    WorkflowNotReady,
    batch_id_for,
    canonical_sha256,
    checked_promoted_from,
    immutable,
    item_id_for,
    require_identifier,
    start_key,
    utc_now,
)
from memorive.documents.inbox.path_policy import PathSecurityPolicy
from memorive.documents.inbox.store import InboxStore
from memorive.documents.inbox.workload import workload_projection


class SimulatedCrash(RuntimeError):
    pass


_LOG = logging.getLogger(__name__)


def _newest_first(timestamp: str) -> tuple[int, ...]:
    """Newest first: every created_at has utc_now()'s one fixed format, so negated characters reverse the
    time order.
    """
    return tuple(-ord(character) for character in timestamp)


def _freeze_selection(method):
    @wraps(method)
    def locked(self,*args,**kwargs):
        with self._dispatch_lock:
            return method(self,*args,**kwargs)
    return locked


# The item of an analysis asked of a card (documents/workflow/card_analysis.py ITEM_KIND): it refers to a delivered card
# and holds no file. Its request is made through request_card_analysis below.
_CARD_ANALYSIS = "CARD_ANALYSIS"


def _asked_fields(item: Mapping[str, Any]) -> dict[str, Any]:
    """What an analysis asked of a card shows of its request: the card it is about and the question as typed."""
    if item.get("item_kind") != _CARD_ANALYSIS:
        return {}
    return {"card_ref": immutable(item.get("card_ref")), "user_question": item.get("user_question")}


class InboxController:
    def __init__(
        self,
        *,
        source_roots: Sequence[Path | str],
        data_root: Path | str,
        maximum_bytes: int = 64 * 1024 * 1024,
        minimum_free_bytes: int = 1024 * 1024,
        probe_overrides: Mapping[str, Mapping[str, Any]] | None = None,
        include_sample_projection: bool = True,
        job_state_provider=None,
    ):
        self.data_root = Path(data_root).resolve(strict=False)
        windows_io_path(self.data_root).mkdir(parents=True, exist_ok=True)
        self.bound_root = self.data_root / "bound"
        self.staging_root = self.data_root / "staging"
        self.trash_root = self.data_root / "session_trash"
        for root in (self.bound_root, self.staging_root, self.trash_root):
            windows_io_path(root).mkdir(parents=True, exist_ok=True)
            if not root.resolve(strict=False).is_relative_to(self.data_root):
                raise InboxError("INBOX_DATA_ROOT_ESCAPE")
        self.path_policy = PathSecurityPolicy(
            source_roots,
            self.bound_root,
            maximum_bytes=maximum_bytes,
            minimum_free_bytes=minimum_free_bytes,
            probe_overrides=probe_overrides,
        )
        self.store = InboxStore(self.data_root / "inbox_store.sqlite3")
        self.binder = FileImportBinder(self.bound_root)
        self.include_sample_projection = bool(include_sample_projection)
        self.job_state_provider = job_state_provider
        self._dispatch_lock = threading.RLock()
        self.work_index = None
        # Of papers in other storage locations, which have no original here (documents/storage); service_main.py sets it.
        self.mover = None

    @property
    def work_index(self):
        return self._work_index

    @work_index.setter
    def work_index(self,value):
        self._work_index=value
        self.store.change_listener=self._synchronize_work_index

    def _synchronize_work_index(self,row):
        if self.work_index and row.get('bibliographic_identity') and row.get('content_sha256'):
            self.work_index.synchronize_file(row,row['bibliographic_identity'])

    def _elsewhere(self, sha256) -> bool:
        """Whether a paper's products, its original among them, are in another storage location."""
        return self.mover is not None and self.mover.copies.elsewhere(str(sha256))

    def _storage_location(self, item) -> str | None:
        """The storage location a paper is in or on its way to; None: there is only the data."""
        if self.mover is None or item.get("item_kind") == "SESSION_REFINEMENT":
            return None
        sha256 = item.get("content_sha256")
        return self.mover.belongs(sha256) if sha256 else item.get("storage_location")

    def _dropped(self, item) -> None:
        sha256 = item.get("content_sha256")
        if item.get("item_kind") == _CARD_ANALYSIS:
            return   # an analysis asked of a card holds no file of the paper
        if self.mover is not None and sha256 and not self.store.active_content_items(sha256, exclude_item_id=item["item_id"]):
            self.mover.dropped(sha256)

    def _accessible_duplicate(self,item_id):
        try:
            row=self.store.read_item(item_id)
            if row['state'] in {'TRASHED','DELETED','DEDUPLICATED'} or not row.get('bound_locator'):
                return None
            if windows_io_path(self.path_of(row['bound_locator'])).is_file() or self._elsewhere(row.get('content_sha256')):
                return row
            # A paper whose original stays in Zotero or Obsidian has no inbox copy once processed: it is the same
            # paper while that file is the processed one (documents/storage/external.py).
            from memorive.documents.storage import external
            held = row.get('held_elsewhere')
            return row if held and external.where(held)[0] == external.PRESENT else None
        except InboxError:
            return None

    def _trash_custody(self,item_id,source,target,content_sha):
        # Undo plus reimport can create two live references to the same bound bytes.
        # Moving one reference to trash must not remove the other reference's file.
        shared=any(row.get('bound_locator')==self._locator(source)
            for row in self.store.active_content_items(content_sha,exclude_item_id=item_id))
        if shared:
            shutil.copy2(windows_io_path(source),windows_io_path(target))
        else:
            os.replace(windows_io_path(source),windows_io_path(target))

    @staticmethod
    def get_contract() -> dict[str, Any]:
        return {
            "schema_version": "InboxImportContract-v1",
            "contract_revision": CONTRACT_REVISION,
            "copy_semantics": "COPY_SOURCE_BYTES_TO_CONTENT_ADDRESSED_SANDBOX_CUSTODY",
            "source_move_or_delete": False,
            "dedupe_identity": "SHA256_OF_BOUND_BYTES",
            "same_name_different_content": "ALLOW_WITH_EXPLICIT_CONFLICT_RECEIPT",
            "display_states": immutable(DISPLAY_STATES),
            "dispatch_boundary": "DURABLE_INTENT_THEN_Core_WORKER",
            "retention": {
                "soft_delete": "SESSION_TRASH",
                "undo_redo": "UNTIL_APPLICATION_CLOSE",
                "permanent_delete": False,
                "close_action": "SYSTEM_RECYCLE_HANDOFF_PLAN_ONLY",
            },
            "office_preview": "PROPERTY_ONLY",
            "external_calls": 0,
        }

    def _locator(self, path: Path) -> str:
        resolved = path.resolve(strict=False)
        if not resolved.is_relative_to(self.data_root):
            raise InboxError("INBOX_BOUND_PATH_OUTSIDE_DATA_ROOT")
        return resolved.relative_to(self.data_root).as_posix()

    def path_of(self, locator: str) -> Path:
        """The file a stored locator names, inside the inbox data folder (also used by the document worker)."""
        if not isinstance(locator, str) or not locator or ".." in Path(locator).parts:
            raise InboxError("INBOX_LOCATOR_INVALID")
        resolved = (self.data_root / locator).resolve(strict=False)
        if not resolved.is_relative_to(self.data_root):
            raise InboxError("INBOX_LOCATOR_OUTSIDE_DATA_ROOT")
        return resolved

    @staticmethod
    def _error_payload(error: InboxError) -> dict[str, Any]:
        return {
            "schema_version": "InboxFileError-v1",
            "code": error.code,
            "retryable": error.retryable,
            "scope": "FILE",
            "global_capability_block": False,
        }

    def _mark_error(self, item_id: str, error: InboxError) -> dict[str, Any]:
        return self.store.update_item(
            item_id,
            "IMPORT_FAILED",
            lambda row: row.update({"state": "ERROR", "error": self._error_payload(error), "newly_imported": False}),
        )

    def _finalize_binding(self, item_id: str, preflight: Mapping[str, Any], binding: Mapping[str, Any]) -> dict[str, Any]:
        bound_path = Path(str(binding["bound_path"]))
        locator = self._locator(bound_path)
        content_sha = str(binding["sha256"])
        from memorive.research.discovery.work_index import own_file_metadata
        identity = own_file_metadata(bound_path)
        work_binding = self.work_index.bind_file({'item_id':item_id,'content_sha256':content_sha,'state':'QUEUED'},identity,target_resolver=self._accessible_duplicate) if self.work_index else None
        duplicate = (self._accessible_duplicate(work_binding['duplicate_item_id']) if work_binding and work_binding.get('duplicate_item_id') else None)
        if duplicate is None:
            duplicate=next((row for row in self.store.active_content_items(content_sha,exclude_item_id=item_id)
                if self._accessible_duplicate(row['item_id'])),None)
        if duplicate is not None:
            if self._elsewhere(content_sha):
                self.mover.look(content_sha)  # the copy just made is cleared again
            return self.store.update_item(
                item_id,
                "IMPORT_DEDUPLICATED",
                lambda row: row.update(
                    {
                        "state": "DEDUPLICATED",
                        "bibliographic_identity": identity, "work_binding": work_binding,
                        "content_sha256": content_sha,
                        "bound_locator": locator,
                        "duplicate_of": duplicate["item_id"],
                        "dedupe_receipt": {
                            "schema_version": "InboxDedupeReceipt-v1",
                            "status": "DUPLICATE_REUSED",
                            "content_sha256": content_sha,
                            "existing_item_id": duplicate["item_id"],
                            "new_dispatch_effects": 0,
                        },
                        "error": None,
                    }
                ),
            )
        same_name = [
            row
            for row in self.store.list_items()
            if row["item_id"] != item_id
            and row.get("source_name", "").casefold() == str(preflight["source_name"]).casefold()
            and row.get("content_sha256") not in {None, content_sha}
            and row["state"] not in {"TRASHED", "DEDUPLICATED"}
        ]
        workload = workload_projection(bound_path, str(preflight["extension"]), int(binding["bytes"]))
        if self.mover is not None:
            self.mover.imported(content_sha, self.store.read_item(item_id).get("storage_location"))
        return self.store.update_item(
            item_id,
            "IMPORT_BOUND",
            lambda row: row.update(
                {
                    "state": "QUEUED",
                    "bibliographic_identity": identity, "work_binding": work_binding,
                    "content_sha256": content_sha,
                    "bound_locator": locator,
                    "bytes": int(binding["bytes"]),
                    # An original held elsewhere is the file with the bytes memo bound and processes, not what the app said
                    # earlier: another reader may have saved into it since.
                    **({"held_elsewhere": dict(row["held_elsewhere"], sha256=str(content_sha).upper(), bytes=int(binding["bytes"]))}
                       if row.get("held_elsewhere") else {}),
                    # The version of the research attachment it came from is the bytes bound here.
                    **({"promoted_from": dict(row["promoted_from"], sha256=str(content_sha).upper())} if row.get("promoted_from") else {}),
                    "extension": str(preflight["extension"]),
                    "source_identity": immutable(binding["source_identity"]),
                    "source_handle_stable_during_copy": True,
                    "workload": workload,
                    "same_name_different_content": bool(same_name),
                    "conflicting_item_ids": [row["item_id"] for row in same_name],
                    "newly_imported": True,
                    "error": None,
                }
            ),
        )

    @_freeze_selection
    def _bind_item(
        self,
        item_id: str,
        source: Path | str,
        *,
        expected_sha256: str | None = None,
        failpoint: str | None = None,
    ) -> dict[str, Any]:
        preflight = self.path_policy.inspect(source)
        if preflight["injected_changed"]:
            raise InboxError("IMPORT_SOURCE_CHANGED_DURING_BIND", retryable=True)
        if preflight["injected_copy_interrupt"]:
            partial = self.staging_root / f"{item_id}.partial"
            source_io = windows_io_path(Path(str(preflight["source_path"])))
            partial_io = windows_io_path(partial)
            with source_io.open("rb") as source_stream, partial_io.open("xb") as target:
                target.write(source_stream.read(max(1, int(preflight["bytes"]) // 2)))
                target.flush()
                os.fsync(target.fileno())
            self.store.update_item(
                item_id,
                "IMPORT_COPY_INTERRUPTED",
                lambda row: row.update({"pending_staging_locator": self._locator(partial)}),
            )
            raise SimulatedCrash("SIMULATED_COPY_INTERRUPTION")
        binding = self.binder.bind(str(preflight["source_path"]))
        if expected_sha256 and binding["sha256"].upper() != expected_sha256:
            raise InboxError("IMPORT_SOURCE_CHANGED_DURING_BIND")
        pending = {
            "content_sha256": binding["sha256"],
            "bound_locator": self._locator(Path(str(binding["bound_path"]))),
            "bytes": binding["bytes"],
            "extension": preflight["extension"],
            "source_identity": binding["source_identity"],
            "preflight": immutable(preflight),
        }
        self.store.update_item(
            item_id,
            "IMPORT_COPY_DURABLE",
            lambda row: row.update({"pending_binding": pending}),
        )
        if failpoint == "after_copy":
            raise SimulatedCrash("SIMULATED_CRASH_AFTER_COPY")
        return self._finalize_binding(item_id, preflight, binding)

    def _confirmed_snapshot(self, plan_hash):
        """Only the service builds the executable snapshot. Compare the same one that will be enqueued."""
        from memorive.documents.workflow.plan_summary import plan_summary
        provider = getattr(self, "workflow_snapshot_provider", None)
        snapshot = provider() if provider else None
        if not snapshot or not snapshot["configuration_ready"] or canonical_sha256(plan_summary(snapshot)) != plan_hash:
            raise BatchPlanChanged()
        return snapshot

    @_freeze_selection
    def _start_confirmed(self, item, expected_sha256, plan_hash, snapshot):
        if item["state"] == "DEDUPLICATED":
            item = self.store.read_item(item["duplicate_of"])
        if item["state"] != "QUEUED" or item.get("job_id"):
            return []
        if item["content_sha256"].upper() != expected_sha256:
            raise InboxError("IMPORT_SOURCE_CHANGED_DURING_BIND")
        item_id = item["item_id"]
        if self.store.has_pending_intent(item_id):
            return []  # Follow a start that survived a desktop restart or belongs to the original.
        return [self._dispatch(item_id, idempotency_key=start_key(item_id),
                               snapshot=snapshot or self._confirmed_snapshot(plan_hash))]

    def import_paths(
        self,
        paths: Sequence[Path | str],
        *,
        request_id: str,
        source_kind: str = "picker",
        storage_location: str | None = None,
        held_elsewhere: Sequence[Mapping[str, Any] | None] | None = None,
        promoted_from: Sequence[Mapping[str, Any] | None] | None = None,
        confirmed_plan_sha256: str | None = None,
        expected_sha256: str | None = None,
        failpoint: str | None = None,
    ) -> dict[str, Any]:
        """storage_location: where the papers go when they are processed; None: the default location.
        held_elsewhere: for each path, where its original stays (a PDF of Zotero or Obsidian; documents/storage/
        external.py) or None; the inbox's copy of such a paper goes once it has been processed.
        promoted_from: for each path, where Memorive kept the file before (a research attachment taken into the
        library; contracts.py checked_promoted_from) or None."""
        accepted_request = require_identifier(request_id, "request_id")
        if source_kind not in {"picker", "drop", "sample"}:
            raise InboxError("INBOX_IMPORT_SOURCE_KIND_INVALID")
        from memorive.documents.storage import external
        try:
            elsewhere = [external.checked(value) for value in (held_elsewhere or [None] * len(paths))]
        except (ValueError, TypeError):
            raise InboxError("INBOX_HELD_ELSEWHERE_INVALID") from None
        if len(elsewhere) != len(paths):
            raise InboxError("INBOX_HELD_ELSEWHERE_INVALID")
        origins = [checked_promoted_from(value) for value in (promoted_from or [None] * len(paths))]
        if len(origins) != len(paths):
            raise InboxError("INBOX_PROMOTED_FROM_INVALID")
        if storage_location is not None:
            require_identifier(storage_location, "storage_location")
        if not isinstance(paths, Sequence) or isinstance(paths, (str, bytes)) or not 1 <= len(paths) <= 32:
            raise InboxError("INBOX_IMPORT_PATH_COUNT_INVALID")
        if confirmed_plan_sha256 is not None or expected_sha256 is not None:
            if len(paths) != 1 or source_kind != "picker" or not all(
                isinstance(h, str) and re.fullmatch(r"[0-9A-F]{64}", h) for h in (confirmed_plan_sha256, expected_sha256)
            ):
                raise InboxError("INBOX_BATCH_CONFIRMATION_INVALID")
        batch_id = batch_id_for(accepted_request)
        resolved_paths = [Path(os.fspath(path)).resolve(strict=False) for path in paths]
        if source_kind == "sample":
            sample_manifest = []
            for path in resolved_paths:
                path_io = windows_io_path(path)
                digest = hashlib.sha256()
                with path_io.open("rb") as stream:
                    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                        digest.update(chunk)
                sample_manifest.append(
                    {
                        "name": path.name,
                        "bytes": path_io.stat().st_size,
                        "sha256": digest.hexdigest().upper(),
                    }
                )
            locator_set_sha256 = canonical_sha256(sample_manifest)
        else:
            locator_set_sha256 = canonical_sha256([str(path) for path in resolved_paths])
        batch, replayed_batch = self.store.create_or_get_batch(
            {
                "schema_version": "InboxImportBatch-v1",
                "batch_id": batch_id,
                "request_id": accepted_request,
                "request_sha256": locator_set_sha256,
                "source_kind": source_kind,
                "state": "IMPORTING",
                "item_ids": [],
                "created_at": utc_now(),
                "updated_at": utc_now(),
            }
        )
        # A new confirmed import must be refused before leaving an auto-runnable item behind.
        # On replay, check for an existing job or pending intent before consulting settings again.
        snapshot = self._confirmed_snapshot(confirmed_plan_sha256) if confirmed_plan_sha256 and not batch["item_ids"] else None
        results = []
        for index, source in enumerate(paths):
            source_name = Path(os.fspath(source)).name
            item_id = item_id_for(accepted_request, index, source_name)
            item, replayed = self.store.create_or_get_item(
                {
                    "schema_version": "InboxItem-v1",
                    "item_id": item_id,
                    "batch_id": batch_id,
                    "source_name": source_name,
                    "source_kind": source_kind,
                    "state": "IMPORTING",
                    "display_state": None,
                    "content_sha256": None,
                    "bound_locator": None,
                    "job_id": "",
                    "bytes": None,
                    "extension": None,
                    "source_identity": None,
                    "workload": None,
                    "starred": False,
                    "newly_imported": False,
                    "error": None,
                    "dispatch_attempt": 0,
                    "version": 1,
                    "created_at": utc_now(),
                    "updated_at": utc_now(),
                    **({"awaiting_batch_start": True} if confirmed_plan_sha256 else {}),
                    **({} if storage_location is None else {"storage_location": storage_location}),
                    **({} if elsewhere[index] is None else {"held_elsewhere": elsewhere[index]}),
                    **({} if origins[index] is None else {"promoted_from": origins[index]}),
                }
            )
            if item_id not in batch["item_ids"]:
                batch = self.store.update_batch(batch_id, lambda row, value=item_id: row["item_ids"].append(value))
            if replayed and item["state"] != "IMPORTING":
                results.append({"item": item, "replayed": True})
                continue
            if failpoint == "after_placeholder":
                raise SimulatedCrash("SIMULATED_CRASH_AFTER_PLACEHOLDER")
            try:
                item = self._bind_item(item_id, source, expected_sha256=expected_sha256, failpoint=failpoint)
            except SimulatedCrash:
                raise
            except InboxError as error:
                item = self._mark_error(item_id, error)
            except ValueError as error:
                item = self._mark_error(item_id, InboxError(str(error), retryable=True))
            results.append({"item": item, "replayed": replayed})
        states = [row["item"]["state"] for row in results]
        final_state = "COMPLETE" if all(state in {"QUEUED", "DEDUPLICATED"} for state in states) else "PARTIAL_ERROR"
        batch = self.store.update_batch(batch_id, lambda row: row.update({"state": final_state}))
        auto_dispatch = []
        if confirmed_plan_sha256:
            auto_dispatch = self._start_confirmed(results[0]["item"], expected_sha256, confirmed_plan_sha256, snapshot)
        elif self.get_auto_run()["enabled"]:
            for result in results:
                if result["item"]["state"] == "QUEUED":
                    try:
                        auto_dispatch.append(
                            self.dispatch(
                                result["item"]["item_id"],
                                idempotency_key=start_key(result["item"]["item_id"]),
                            )
                        )
                    except WorkflowNotReady:
                        pass  # it waits in the inbox until the models are set
        return {
            "schema_version": "InboxImportBatchReceipt-v1",
            "batch": batch,
            "items": results,
            "replayed_batch": replayed_batch,
            "auto_dispatch": auto_dispatch,
            "source_files_moved_or_deleted": 0,
            "production_ingestion_effects": 0,
        }

    def enqueue_session_refinement(
        self,
        *,
        local_projection_id: str,
        display_name: str,
        source_snapshot_sha256: str,
        selected_profile_ref: str,
        message_count: int,
        idempotency_key: str,
        language_context: dict | None = None,
    ) -> dict[str, Any]:
        from memorive.platform.language import validate
        if language_context is not None:
            language_context=validate(language_context)
        projection_id = require_identifier(
            local_projection_id, "local_projection_id"
        )
        key = require_identifier(idempotency_key, "idempotency_key")
        if (
            not isinstance(display_name, str)
            or not display_name.strip()
            or len(display_name.strip()) > 160
        ):
            raise InboxError("INBOX_REFINEMENT_DISPLAY_NAME_INVALID")
        if (
            not isinstance(source_snapshot_sha256, str)
            or not re.fullmatch(r"[0-9A-Fa-f]{64}", source_snapshot_sha256)
        ):
            raise InboxError("INBOX_REFINEMENT_SNAPSHOT_INVALID")
        if (
            not isinstance(selected_profile_ref, str)
            or not selected_profile_ref.strip()
            or len(selected_profile_ref.strip()) > 192
        ):
            raise InboxError("INBOX_REFINEMENT_PROFILE_INVALID")
        if (
            isinstance(message_count, bool)
            or not isinstance(message_count, int)
            or not 1 <= message_count <= 100_000
        ):
            raise InboxError("INBOX_REFINEMENT_MESSAGE_COUNT_INVALID")
        snapshot_sha256 = source_snapshot_sha256.upper()
        profile_ref = selected_profile_ref.strip()
        fingerprint = canonical_sha256(
            {
                "local_projection_id": projection_id,
                **({"language_context":language_context} if language_context is not None else {}),
                "source_snapshot_sha256": snapshot_sha256,
                "selected_profile_ref": profile_ref,
            }
        )
        item_id = f"inbox_refine_{hashlib.sha256(key.encode('utf-8')).hexdigest()[:20]}"
        batch_id = f"batch_refine_{hashlib.sha256(('batch\0' + key).encode('utf-8')).hexdigest()[:20]}"
        now = utc_now()
        self.store.create_or_get_batch(
            {
                "schema_version": "InboxImportBatch-v1",
                "batch_id": batch_id,
                "request_id": key,
                "request_sha256": fingerprint,
                "source_kind": "session_refinement",
                "state": "COMPLETE",
                "item_ids": [item_id],
                "created_at": now,
                "updated_at": now,
            }
        )
        item, replayed = self.store.create_or_get_item(
            {
                "schema_version": "InboxItem-v1",
                "item_id": item_id,
                "batch_id": batch_id,
                "item_kind": "SESSION_REFINEMENT",
                "source_name": display_name.strip(),
                "source_kind": "session_refinement",
                "local_projection_id": projection_id,
                **({"language_context":language_context} if language_context is not None else {}),
                "source_snapshot_sha256": snapshot_sha256,
                "selected_profile_ref": profile_ref,
                "message_count": message_count,
                "job_id": "",
                "state": "QUEUED",
                "display_state": "已排队",
                "content_sha256": snapshot_sha256,
                "bound_locator": None,
                "bytes": 0,
                "extension": None,
                "source_identity": None,
                "workload": {"kind": "MESSAGES", "label": "消息", "value": message_count},
                "starred": False,
                "newly_imported": True,
                "error": None,
                "dispatch_attempt": 0,
                "version": 1,
                "created_at": now,
                "updated_at": now,
            }
        )
        if replayed:
            if (
                item.get("local_projection_id") != projection_id
                or item.get("source_snapshot_sha256") != snapshot_sha256
                or item.get("selected_profile_ref") != profile_ref
            ):
                raise InboxError("INBOX_REFINEMENT_IDEMPOTENCY_CONFLICT")
        return {
            "schema_version": "InboxSessionRefinementEnqueueReceipt-v1",
            "item": item,
            "replayed": replayed,
            "status": "ALREADY_QUEUED" if replayed else "QUEUED",
        }

    def find_session_refinement(
        self, local_projection_id: str
    ) -> dict[str, Any] | None:
        projection_id = require_identifier(
            local_projection_id, "local_projection_id"
        )
        matches = [
            item
            for item in self.store.list_items()
            if item.get("item_kind") == "SESSION_REFINEMENT"
            and item.get("local_projection_id") == projection_id
            and item.get("state") in {"QUEUED", "PROCESSING", "ERROR"}
        ]
        matches.sort(key=lambda row: str(row.get("created_at") or ""), reverse=True)
        return immutable(matches[0]) if matches else None

    def begin_session_refinement(
        self, item_id: str, *, job_id: str
    ) -> dict[str, Any]:
        require_identifier(item_id, "item_id")
        require_identifier(job_id, "job_id")
        item = self.store.read_item(item_id)
        if item.get("item_kind") != "SESSION_REFINEMENT":
            raise InboxError("INBOX_REFINEMENT_ITEM_REQUIRED")
        if item.get("state") == "PROCESSING" and item.get("job_id") == job_id:
            return self.store.update_item(item_id, 'REFINEMENT_ADMITTED', lambda row: row.update(execution_waiting=False))
        if item.get("state") != "QUEUED":
            raise InboxError("INBOX_REFINEMENT_START_STATE_INVALID")
        return self.store.update_item(
            item_id,
            "SESSION_REFINEMENT_STARTED",
            lambda row: row.update(
                {
                    "state": "PROCESSING",
                    "execution_waiting": False,
                    "display_state": "处理中",
                    "job_id": job_id,
                    "newly_imported": False,
                    "dispatch_attempt": int(row.get("dispatch_attempt", 0)) + 1,
                }
            ),
        )

    def complete_session_refinement(
        self,
        item_id: str,
        *,
        succeeded: bool,
        error_code: str = "",
    ) -> dict[str, Any]:
        require_identifier(item_id, "item_id")
        item = self.store.read_item(item_id)
        if item.get("item_kind") != "SESSION_REFINEMENT":
            raise InboxError("INBOX_REFINEMENT_ITEM_REQUIRED")
        if item.get("state") in {"TRASHED", "HANDED_OFF"}:
            return item
        if succeeded:
            return self.store.update_item(
                item_id,
                "SESSION_REFINEMENT_COMPLETED",
                lambda row: row.update(
                    {
                        "state": "HANDED_OFF",
                        "display_state": None,
                        "error": None,
                    }
                ),
            )
        accepted_error = (
            error_code
            if isinstance(error_code, str)
            and re.fullmatch(r"[A-Z][A-Z0-9_:-]{0,159}", error_code)
            else "SESSION_REFINEMENT_EXECUTION_FAILED"
        )
        return self.store.update_item(
            item_id,
            "SESSION_REFINEMENT_FAILED",
            lambda row: row.update(
                {
                    "state": "ERROR",
                    "display_state": "异常",
                    "error": self._error_payload(
                        InboxError(accepted_error, retryable=True)
                    ),
                }
            ),
        )

    def cancel_session_refinement(
        self, item_id: str, *, operation_id: str
    ) -> dict[str, Any]:
        require_identifier(item_id, "item_id")
        require_identifier(operation_id, "operation_id")
        item = self.store.read_item(item_id)
        if item.get("item_kind") != "SESSION_REFINEMENT":
            raise InboxError("INBOX_REFINEMENT_ITEM_REQUIRED")
        if item.get("state") == "TRASHED":
            return {
                "schema_version": "InboxSessionRefinementCancelReceipt-v1",
                "item_id": item_id,
                "replayed": True,
                "permanent_deletes": 0,
                "status": "CANCELLED",
            }
        if item.get("state") not in {"QUEUED", "PROCESSING", "ERROR"}:
            raise InboxError("INBOX_REFINEMENT_CANCEL_STATE_INVALID")
        if item.get("state") != "ERROR":
            item = self.store.update_item(
                item_id,
                "SESSION_REFINEMENT_CANCELLED",
                lambda row: row.update(
                    {
                        "state": "ERROR",
                        "display_state": "异常",
                        "error": self._error_payload(
                            InboxError("SESSION_REFINEMENT_CANCELLED", retryable=False)
                        ),
                    }
                ),
            )
        removal = self.soft_delete([item_id], operation_id=operation_id)
        return {
            "schema_version": "InboxSessionRefinementCancelReceipt-v1",
            "item_id": item_id,
            "previous_state": item.get("state"),
            "removal": removal,
            "replayed": False,
            "permanent_deletes": 0,
            "status": "CANCELLED",
        }

    def get_auto_run(self) -> dict[str, Any]:
        return self.store.get_setting(
            "auto_run",
            {
                "schema_version": "InboxAutoRunSetting-v1",
                "enabled": False,
                "dispatch_boundary": "DURABLE_INTENT_ONLY",
                "updated_at": None,
            },
        )

    def set_auto_run(self, enabled: bool) -> dict[str, Any]:
        if not isinstance(enabled, bool):
            raise InboxError("INBOX_AUTO_RUN_VALUE_INVALID")
        setting = self.store.set_setting(
            "auto_run",
            {
                "schema_version": "InboxAutoRunSetting-v1",
                "enabled": enabled,
                "dispatch_boundary": "DURABLE_INTENT_ONLY",
                "updated_at": utc_now(),
                "production_ingestion": True,
            },
        )
        dispatched_item_ids: list[str] = []
        new_dispatch_count = 0
        if enabled:
            candidates = sorted(
                (
                    item
                    for item in self.store.list_items()
                    if item.get("state") == "QUEUED"
                    and not item.get("awaiting_batch_start")
                    and item.get("item_kind", "FILE") == "FILE"
                    and item.get("source_kind") in {"picker", "drop"}
                    and item.get("content_sha256")
                    and item.get("bound_locator")
                ),
                key=lambda item: (
                    0 if item.get("starred") else 1,
                    str(item.get("created_at") or ""),
                    str(item.get("item_id") or ""),
                ),
            )
            for item in candidates:
                next_attempt = int(item.get("dispatch_attempt", 0)) + 1
                try:
                    with self._dispatch_lock:
                        if self.store.has_pending_intent(item["item_id"]):
                            continue  # the worker has not yet bound the already requested job
                        receipt = self.dispatch(item["item_id"], idempotency_key=f"core-auto:{item['item_id']}:{next_attempt}")
                except WorkflowNotReady:
                    break  # every other file waits for the same models
                dispatched_item_ids.append(str(item["item_id"]))
                if receipt.get("replayed") is not True:
                    new_dispatch_count += 1
        return {
            **setting,
            "dispatched_item_ids": dispatched_item_ids,
            "new_dispatch_count": new_dispatch_count,
        }

    @_freeze_selection
    def release_failed(self, job_id: str, processed_job_id: str = "") -> dict[str, Any]:
        """A deleted failed task: the file waits to be started anew, with the settings of then, when automatic
        execution is next turned on. Not at once, which would cost model calls nobody asked for. One already
        processed by processed_job_id is done.
        """

        require_identifier(job_id, "job_id")
        released = []
        state = ({"state": "HANDED_OFF", "display_state": None, "job_id": processed_job_id} if processed_job_id
                 else {"state": "QUEUED", "display_state": "已排队", "job_id": ""})
        for item in self.store.list_items():
            if (item.get("job_id") == job_id and item["state"] == "ERROR" and (item.get("error") or {}).get("retryable")
                    and item.get("item_kind", "FILE") == "FILE"):
                released.append(item["item_id"])
                self.store.update_item(item["item_id"], "FAILED_JOB_RELEASED", lambda row: row.update(
                    {**state, "error": None, "execution_waiting": False}))
        return {"schema_version": "InboxFailedReleaseReceipt-v1", "job_id": job_id, "released_item_ids": released, "status": "PASS"}

    def retry_import(self, item_id: str, source: Path | str, *, retry_id: str) -> dict[str, Any]:
        require_identifier(retry_id, "retry_id")
        current = self.store.read_item(item_id)
        # An analysis asked of a card imports nothing: a failed one is retried from its task.
        if (current["state"] != "ERROR" or not current.get("error", {}).get("retryable")
                or current.get("item_kind") == _CARD_ANALYSIS):
            raise InboxError("INBOX_IMPORT_RETRY_NOT_ALLOWED")
        self.store.update_item(
            item_id,
            "IMPORT_RETRY_STARTED",
            lambda row: row.update({"state": "IMPORTING", "error": None, "dispatch_attempt": int(row["dispatch_attempt"]) + 1}),
        )
        try:
            return self._bind_item(item_id, source)
        except InboxError as error:
            return self._mark_error(item_id, error)

    def recover(self) -> dict[str, Any]:
        recovered = []
        for item in self.store.list_items():
            if item["state"] != "IMPORTING":
                continue
            pending = item.get("pending_binding")
            if pending:
                path = windows_io_path(self.path_of(pending["bound_locator"]))
                observed = hashlib.sha256(path.read_bytes()).hexdigest().upper() if path.is_file() else None
                if observed == pending["content_sha256"]:
                    binding = {
                        "bound_path": str(path),
                        "sha256": pending["content_sha256"],
                        "bytes": pending["bytes"],
                        "source_identity": pending["source_identity"],
                    }
                    recovered.append(self._finalize_binding(item["item_id"], pending["preflight"], binding))
                    continue
            recovered.append(self._mark_error(item["item_id"], InboxError("IMPORT_RECOVERY_INCOMPLETE", retryable=True)))
        pending_intents = []
        for intent in self.store.list_intents():
            # Recover a crash between the durable cancellation receipt and its UI projection.
            if intent["state"] == "CANCELLED":
                self.reconcile_core_cancellation(intent)
            if intent["state"] != "PENDING":
                continue
            item = self.store.read_item(intent["item_id"])
            # A durable outbox intent is only a queued request: the item is not active until the worker has made
            # and bound the real Core job.
            if item["state"] == "PROCESSING" and not item.get("job_id"):
                self.store.update_item(
                    item["item_id"],
                    "DISPATCH_RECOVERED",
                    lambda row: row.update({"state": "QUEUED", "display_state": "已排队", "error": None}),
                )
            pending_intents.append(intent["intent_id"])
        # An analysis asked of a card whose request stopped between its item and its intent: it says so instead of
        # waiting as queued; asking again with the same request writes the intent (card_analysis.request).
        with_intent = {intent["item_id"] for intent in self.store.list_intents()}
        for item in self.store.list_items():
            if (item.get("item_kind") == _CARD_ANALYSIS and item["state"] == "QUEUED" and not item.get("job_id")
                    and item["item_id"] not in with_intent):
                recovered.append(self._mark_error(item["item_id"], InboxError("INBOX_CARD_ANALYSIS_REQUEST_INCOMPLETE",
                                                                              retryable=True)))
        return {
            "schema_version": "InboxRecoveryReceipt-v1",
            "recovered_item_ids": [row["item_id"] for row in recovered],
            "pending_dispatch_intent_ids": pending_intents,
            "duplicate_effects": 0,
            "status": "PASS",
        }

    def reconcile_core_cancellation(self, intent: Mapping[str, Any]) -> bool:
        """Closes the inbox side of a cancelled task, keeping its source and task history."""
        receipt = intent.get("receipt") or {}
        if (intent.get("state") != "CANCELLED"
                or receipt.get("schema_version") != "DesktopCoreExecutionControl-v1"
                or receipt.get("status") != "CANCELLED"
                or receipt.get("item_id") != intent.get("item_id")):
            return False
        item = self.store.read_item(intent["item_id"])
        job_id = receipt.get("job_id")
        if (not job_id or item.get("job_id") != job_id
                or item.get("item_kind") == "SESSION_REFINEMENT"
                or item.get("state") != "PROCESSING"):
            return False
        def close_current(row):
            # A delayed receipt must never close a newer successor binding.
            if row.get("job_id") == job_id and row.get("state") == "PROCESSING":
                row.update(state="HANDED_OFF", terminal_state="CANCELLED",
                           execution_waiting=False, display_state=None, error=None)
        self.store.update_item(item["item_id"], "Core_CANCELLATION_RECONCILED", close_current)
        return True

    @staticmethod
    def _uses_workflow(item: Mapping[str, Any]) -> bool:
        """A file imported with source_kind picker or drop (the Zotero and Obsidian connections import with the default,
        picker) is processed with the models of the workflow; dispatch refuses it while a step has none
        (WorkflowNotReady), and its card says so."""
        return item.get('item_kind') != 'SESSION_REFINEMENT' and item.get('source_kind') in {'picker', 'drop'}

    @_freeze_selection
    def dispatch(self, item_id: str, *, idempotency_key: str, failpoint: str | None = None) -> dict[str, Any]:
        return self._dispatch(item_id, idempotency_key=idempotency_key, failpoint=failpoint)

    def _dispatch(self, item_id, *, idempotency_key, failpoint=None, snapshot=None):
        key = require_identifier(idempotency_key, "idempotency_key")
        item = self.store.read_item(item_id)
        if item["state"] not in {"QUEUED", "ERROR", "PROCESSING"}:
            raise InboxError("INBOX_DISPATCH_STATE_NOT_ALLOWED")
        if not item.get("content_sha256") or not item.get("bound_locator"):
            raise InboxError("INBOX_DISPATCH_INPUT_NOT_BOUND")
        # A first start can race the automatic scan of waiting files. Either follows an existing start.
        for prior in self.store.list_intents():
            same_start = (key == start_key(item_id) and prior['item_id'] == item_id and prior['state'] == 'PENDING')
            if prior['idempotency_key'] == key or same_start:
                if prior['item_id'] != item_id:
                    raise InboxError('INBOX_IDEMPOTENCY_CONFLICT')
                return {'schema_version':'InboxDispatchEnqueueReceipt-v1','intent':prior,'replayed':True}
        params = {
            "contract_revision": CONTRACT_REVISION,
            "item_id": item_id,
            "batch_id": item["batch_id"],
            "content_sha256": item["content_sha256"],
            "bound_locator": item["bound_locator"],
            "bytes": item["bytes"],
            "effect": "START_JOB_INTENT",
            "production_ingestion_performed": False,
        }
        if item.get("awaiting_batch_start") and snapshot is None:
            raise BatchPlanChanged()
        if self._uses_workflow(item):
            provider=getattr(self,'workflow_snapshot_provider',None)
            if snapshot is not None or provider:
                # The plan (whether the analysis runs) is the workflow's, set in the settings; dispatch freezes it.
                params['workflow_snapshot']=snapshot if snapshot is not None else provider()
                if params['workflow_snapshot'].get('configuration_ready') is not True:
                    raise WorkflowNotReady()  # before any intent is written (contracts.py)
                params['literature_review']={'logic_selected':bool(item.get('logic_review_selected',False)),
                    'data_bindings':item.get('data_review_bindings',[]),'source_sha256':item['content_sha256']}
        params_sha = canonical_sha256(params)
        intent_id = "intent_" + hashlib.sha256(f"{key}\0{params_sha}".encode("utf-8")).hexdigest()[:24]
        if item["state"] == "ERROR":
            # Queued, and unbound from the failed task it may name (that task is finished), before the intent is
            # written: a worker taking the intent binds the new task only to a queued file, and takes a file that
            # still names a task for a duplicate start. A crash before the intent leaves a queued file to start again.
            self.store.update_item(
                item_id,
                "DISPATCH_QUEUED",
                lambda row: row.update({"state": "QUEUED", "display_state": "已排队", "error": None, "job_id": ""}),
            )
        intent, replayed = self.store.enqueue_intent(
            {
                "schema_version": "InboxDispatchIntent-v1",
                "intent_id": intent_id,
                "item_id": item_id,
                "idempotency_key": key,
                "params": params,
                "params_sha256": params_sha,
                "state": "PENDING",
                "created_at": utc_now(),
                "updated_at": utc_now(),
                "provider_calls": 0,
                "external_model_calls": 0,
            }
        )
        if failpoint == "after_enqueue":
            raise SimulatedCrash("SIMULATED_CRASH_AFTER_OUTBOX_ENQUEUE")
        return {"schema_version": "InboxDispatchEnqueueReceipt-v1", "intent": intent, "replayed": replayed}

    @_freeze_selection
    def set_logic_review(self, item_id: str, *, selected: bool) -> dict[str, Any]:
        if not isinstance(selected,bool):
            raise InboxError('INBOX_LOGIC_SELECTION_INVALID')
        def change(row):
            if row.get('item_kind')=='SESSION_REFINEMENT' or row.get('state') not in {'QUEUED','ERROR'} or row.get('job_id'):
                raise InboxError('INBOX_REVIEW_ALREADY_DISPATCHED')
            if self.store.has_pending_intent(item_id):
                raise InboxError('INBOX_REVIEW_ALREADY_DISPATCHED')
            row['logic_review_selected']=selected
        return self.store.update_item(item_id,'LOGIC_REVIEW_SELECTION',change)

    @_freeze_selection
    def set_data_bindings(self, item_id: str, *, bindings: list) -> dict[str, Any]:
        from memorive.documents.data_review.engine import MAX_RULES
        if not isinstance(bindings,list) or len(bindings)>MAX_RULES or any(not isinstance(r,dict) for r in bindings):
            raise InboxError('INBOX_DATA_BINDINGS_INVALID')
        def change(row):
            if row.get('job_id') or row.get('state') not in {'QUEUED','ERROR'} or self.store.has_pending_intent(item_id):
                raise InboxError('INBOX_REVIEW_ALREADY_DISPATCHED')
            row['data_review_bindings']=immutable(bindings)
        return self.store.update_item(item_id,'DATA_REVIEW_BINDINGS',change)

    def bind_core_job(self, item_id: str, *, job_id: str) -> dict[str, Any]:
        require_identifier(item_id, "item_id")
        require_identifier(job_id, "job_id")
        item = self.store.read_item(item_id)
        if item.get("item_kind") == "SESSION_REFINEMENT":
            raise InboxError("INBOX_CORE_DOCUMENT_ITEM_REQUIRED")
        existing = item.get("job_id")
        if existing:
            if existing != job_id:
                raise InboxError("INBOX_Core_JOB_BINDING_CONFLICT")
            return item
        if item.get("state") not in {"QUEUED", "PROCESSING"}:
            raise InboxError("INBOX_Core_JOB_BINDING_STATE_INVALID")
        return self.store.update_item(
            item_id,
            "Core_JOB_BOUND",
            lambda row: row.update(
                {
                    "state": "PROCESSING", "execution_waiting": True,
                    **({"awaiting_batch_start": False} if row.get("awaiting_batch_start") else {}),
                    "job_id": job_id,
                    "display_state": "处理中",
                    "newly_imported": False,
                    "dispatch_attempt": int(row["dispatch_attempt"]) + 1,
                }
            ),
        )

    def dispatch_core_successor(
        self,
        item_id: str,
        *,
        predecessor_job_id: str,
        successor_job_id: str,
        resume_from_node_id: str,
        idempotency_key: str,
        expected_current_job_id: str | None = None,
    ) -> dict[str, Any]:
        """Create an exact successor intent while preserving predecessor evidence."""

        require_identifier(item_id, "item_id")
        require_identifier(predecessor_job_id, "predecessor_job_id")
        require_identifier(successor_job_id, "successor_job_id")
        require_identifier(resume_from_node_id, "resume_from_node_id")
        key = require_identifier(idempotency_key, "idempotency_key")
        item = self.store.read_item(item_id)
        if item.get("item_kind") == "SESSION_REFINEMENT":
            raise InboxError("INBOX_CORE_DOCUMENT_ITEM_REQUIRED")
        if item.get("state") not in {"ERROR", "HANDED_OFF", "PROCESSING"}:
            raise InboxError("INBOX_Core_SUCCESSOR_STATE_INVALID")
        current_head = expected_current_job_id or predecessor_job_id
        require_identifier(current_head, "expected_current_job_id")
        if item.get("job_id") not in {current_head, successor_job_id}:
            raise InboxError("INBOX_Core_SUCCESSOR_PREDECESSOR_MISMATCH")
        params = {
            "contract_revision": CONTRACT_REVISION,
            "item_id": item_id,
            "batch_id": item["batch_id"],
            "content_sha256": item["content_sha256"],
            "bound_locator": item["bound_locator"],
            "bytes": item["bytes"],
            "effect": "RETRY_Core_FROM_COMPLETED_NODE",
            "predecessor_job_id": predecessor_job_id,
            "successor_job_id": successor_job_id,
            "resume_from_node_id": resume_from_node_id,
            "production_ingestion_performed": False,
        }
        params_sha = canonical_sha256(params)
        intent_id = "intent_" + hashlib.sha256(
            f"{key}\0{params_sha}".encode("utf-8")
        ).hexdigest()[:24]
        intent, replayed = self.store.enqueue_intent(
            {
                "schema_version": "InboxDispatchIntent-v1",
                "intent_id": intent_id,
                "item_id": item_id,
                "idempotency_key": key,
                "params": params,
                "params_sha256": params_sha,
                "state": "PENDING",
                "created_at": utc_now(),
                "updated_at": utc_now(),
                "provider_calls": 0,
                "external_model_calls": 0,
            }
        )
        current = self.store.read_item(item_id)
        if intent["state"] == "PENDING" and (
            current.get("state") != "PROCESSING"
            or current.get("job_id") != successor_job_id
            or current.get("error") is not None
        ):
            self.store.update_item(
                item_id,
                "Core_SUCCESSOR_DISPATCHED",
                lambda row: row.update(
                    {
                        "state": "PROCESSING",
                        "execution_waiting": True,
                        "display_state": "处理中",
                        "error": None,
                        "job_id": successor_job_id,
                        "newly_imported": False,
                        "dispatch_attempt": int(row["dispatch_attempt"]) + 1,
                    }
                ),
            )
        return {
            "schema_version": "DesktopInboxCoreSuccessorIntent-v1",
            "intent": intent,
            "replayed": replayed,
            "predecessor_immutable": True,
            "status": "PASS",
        }

    def record_dispatch_receipt(
        self,
        idempotency_key: str,
        *,
        succeeded: bool,
        terminal: bool,
        reason_code: str = "NONE",
        production_ingestion_performed: bool = False,
        job_id: str | None = None,
        terminal_receipt: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not isinstance(production_ingestion_performed, bool):
            raise InboxError("INBOX_PRODUCTION_INGESTION_FLAG_INVALID")
        if production_ingestion_performed:
            require_identifier(str(job_id or ""), "job_id")
            if not isinstance(terminal_receipt, Mapping):
                raise InboxError("INBOX_Core_TERMINAL_RECEIPT_REQUIRED")
            terminal_job_id = terminal_receipt.get("job_id")
            terminal_state = terminal_receipt.get("terminal_state")
            if terminal_job_id != job_id or terminal_state not in {
                "SUCCEEDED",
                "FAILED",
                "CANCELLED",
            }:
                raise InboxError("INBOX_Core_TERMINAL_RECEIPT_INVALID")
        state = "TERMINAL_SUCCESS" if succeeded and terminal else "ACKNOWLEDGED" if succeeded else "FAILED"
        receipt = {
            "schema_version": "InboxDispatchTerminalReceipt-v1",
            "succeeded": bool(succeeded),
            "terminal": bool(terminal),
            "reason_code": reason_code,
            "synthetic_test_receipt": not production_ingestion_performed,
            "production_ingestion_performed": production_ingestion_performed,
            "job_id": job_id,
            "terminal_receipt_sha256": (
                terminal_receipt.get("receipt_sha256")
                if isinstance(terminal_receipt, Mapping)
                else None
            ),
        }
        intent, replayed = self.store.update_intent(idempotency_key, state, receipt)
        if succeeded:
            self._settle_item(intent["item_id"], "HANDED_OFF" if terminal else "PROCESSING", None, job_id)
        else:
            self.record_dispatch_failure(intent["item_id"], reason_code, job_id=job_id)
        return {"schema_version": "InboxDispatchReceiptResult-v1", "intent": intent, "replayed": replayed}

    def record_dispatch_failure(self, item_id: str, reason_code: str, *, job_id: str | None = None) -> None:
        """The file's task failed, or its dispatch was refused before the task ran (a resume whose kept files are
        gone): the file shows the error and can be started again from the inbox."""
        self._settle_item(item_id, "ERROR", {
            "schema_version": "InboxFileError-v1",
            "code": reason_code,
            "retryable": True,
            "scope": "FILE",
            "global_capability_block": False,
        }, job_id)

    def _settle_item(self, item_id: str, next_state: str, error: Mapping[str, Any] | None, job_id: str | None) -> None:
        current = self.store.read_item(item_id)
        if job_id and current.get("job_id") not in {None, "", job_id}:
            raise InboxError("INBOX_Core_JOB_BINDING_CONFLICT")
        if current["state"] != next_state or current.get("error") != error:
            self.store.update_item(
                item_id,
                "DISPATCH_RECEIPT_RECORDED",
                lambda row: row.update(
                    {
                        "state": next_state,
                        "display_state": None if next_state == "HANDED_OFF" else (
                            "异常" if next_state == "ERROR" else "处理中"
                        ),
                        "error": error,
                        "job_id": job_id or row.get("job_id"),
                    }
                ),
            )

    def cancel_dispatch(self, item_id: str, *, idempotency_key: str) -> dict[str, Any]:
        item = self.store.read_item(item_id)
        if item["state"] not in {"QUEUED", "PROCESSING"}:
            raise InboxError("INBOX_DISPATCH_CANCEL_NOT_ALLOWED")
        intent, replayed = self.store.update_intent(
            idempotency_key,
            "CANCELLED",
            {"schema_version": "InboxDispatchCancelReceipt-v1", "cancelled_before_external_effect": True},
        )
        def cancelled(row):
            row.pop("awaiting_batch_start", None)
            row.update({"state": "QUEUED", "error": None})
        self.store.update_item(item_id, "DISPATCH_CANCELLED", cancelled)
        return {"schema_version": "InboxDispatchCancelResult-v1", "intent": intent, "replayed": replayed}

    def set_starred(self, item_id: str, starred: bool) -> dict[str, Any]:
        if not isinstance(starred, bool):
            raise InboxError("INBOX_STAR_VALUE_INVALID")
        current = self.store.read_item(item_id)
        if current["state"] not in {"QUEUED", "ERROR"}:
            raise InboxError("INBOX_STAR_STATE_NOT_ALLOWED")
        return self.store.update_item(item_id, "STAR_CHANGED", lambda row: row.update({"starred": starred}))

    @_freeze_selection
    def soft_delete(self, item_ids: Sequence[str], *, operation_id: str) -> dict[str, Any]:
        require_identifier(operation_id, "operation_id")
        if not item_ids:
            raise InboxError("INBOX_DELETE_SELECTION_EMPTY")
        accepted_item_ids = list(dict.fromkeys(item_ids))
        existing = self.store.read_operation(operation_id)
        if existing is not None:
            recorded_ids = [
                row.get("item_id")
                for row in existing.get("items", [])
                if isinstance(row, Mapping)
            ]
            if (
                existing.get("kind") != "SOFT_DELETE_BATCH"
                or recorded_ids != accepted_item_ids
            ):
                raise InboxError("INBOX_DELETE_OPERATION_REPLAY_CONFLICT")
            return {
                "schema_version": "InboxSoftDeleteReceipt-v1",
                "operation": existing,
                "success_count": len(recorded_ids),
                "skip_count": 0,
                "skipped": [],
                "permanent_deletes": 0,
                "replayed": True,
            }
        moved = []
        skipped = []
        for item_id in accepted_item_ids:
            item = self.store.read_item(item_id)
            if item.get("item_kind") == _CARD_ANALYSIS:
                # Not a file: an analysis asked of a card is stopped from its task, and undo could not queue it again.
                skipped.append({"item_id": item_id, "reason": "CARD_ANALYSIS_STOPPED_FROM_TASK"})
                continue
            if item["state"] not in {"QUEUED", "ERROR"}:
                skipped.append({"item_id": item_id, "reason": f"STATE_{item['state']}_INELIGIBLE"})
                continue
            cancelled_intent_ids = []
            for intent in self.store.list_intents("PENDING"):
                if intent.get("item_id") != item_id or intent.get("state") != "PENDING":
                    continue
                cancelled, _ = self.store.update_intent(
                    intent["idempotency_key"],
                    "CANCELLED",
                    {
                        "schema_version": "InboxDispatchCancelReceipt-v1",
                        "cancelled_before_external_effect": True,
                        "reason": "ITEM_SOFT_DELETED",
                    },
                )
                cancelled_intent_ids.append(cancelled["intent_id"])
            locator = item.get("bound_locator")
            trash_locator = None
            if locator:
                source = self.path_of(locator)
                io_source = windows_io_path(source)
                if io_source.exists():
                    target = self.trash_root / f"{item_id}_{source.name}"
                    io_target = windows_io_path(target)
                    if io_target.exists():
                        raise InboxError("INBOX_TRASH_COLLISION")
                    self._trash_custody(item_id,source,target,item.get('content_sha256'))
                    trash_locator = self._locator(target)
            self.store.update_item(
                item_id,
                "ITEM_SOFT_DELETED",
                lambda row, previous=item["state"], trash=trash_locator: row.update(
                    {"state": "TRASHED", "pre_trash_state": previous, "trash_locator": trash}
                ),
            )
            self._dropped(item)
            moved.append(
                {
                    "item_id": item_id,
                    "previous_state": item["state"],
                    "bound_locator": locator,
                    "trash_locator": trash_locator,
                    "content_sha256": item.get("content_sha256"),
                    "cancelled_intent_ids": cancelled_intent_ids,
                }
            )
        if not operation_id.startswith("refinement-"):
            self.store.discard_user_operations("UNDONE")
        operation = self.store.create_operation(
            {
                "schema_version": "InboxUndoOperation-v1",
                "operation_id": operation_id,
                "kind": "SOFT_DELETE_BATCH",
                "state": "APPLIED",
                "items": moved,
                "created_at": utc_now(),
                "updated_at": utc_now(),
            }
        )
        return {
            "schema_version": "InboxSoftDeleteReceipt-v1",
            "operation": operation,
            "success_count": len(moved),
            "skip_count": len(skipped),
            "skipped": skipped,
            "permanent_deletes": 0,
            "replayed": False,
        }

    @_freeze_selection
    def undo(self) -> dict[str, Any]:
        operation = self.store.latest_operation("APPLIED", include_internal=False)
        if operation is None:
            raise InboxError("INBOX_UNDO_NOT_AVAILABLE")
        restored = []
        for entry in operation["items"]:
            if entry["trash_locator"]:
                source = self.path_of(entry["trash_locator"])
                target = self.path_of(entry["bound_locator"])
                io_source = windows_io_path(source)
                io_target = windows_io_path(target)
                if io_target.exists():
                    observed = hashlib.sha256(io_target.read_bytes()).hexdigest().upper()
                    if observed != entry["content_sha256"]:
                        raise InboxError("INBOX_UNDO_BOUND_CONFLICT")
                    if io_source.exists():
                        if not io_source.is_file() or hashlib.sha256(io_source.read_bytes()).hexdigest().upper()!=entry["content_sha256"]:
                            raise InboxError("INBOX_UNDO_BOUND_CONFLICT")
                        if not remove_file(io_source):  # Verified redundant session-trash copy; live custody remains.
                            raise PermissionError(str(io_source))  # (read-only like every original; see remove_file)
                else:
                    if not io_source.is_file() or hashlib.sha256(io_source.read_bytes()).hexdigest().upper() != entry["content_sha256"]:
                        raise InboxError("INBOX_UNDO_BOUND_CONFLICT")
                    os.replace(io_source, io_target)
            self.store.update_item(
                entry["item_id"],
                "ITEM_SOFT_DELETE_UNDONE",
                lambda row, previous=entry["previous_state"]: row.update({"state": previous, "trash_locator": None}),
            )
            if self.mover is not None and entry["content_sha256"]:
                self.mover.imported(entry["content_sha256"], self.store.read_item(entry["item_id"]).get("storage_location"))
            restored.append(entry["item_id"])
        self.store.update_operation(operation["operation_id"], "UNDONE")
        return {"schema_version": "InboxUndoReceipt-v1", "operation_id": operation["operation_id"], "restored_item_ids": restored}

    @_freeze_selection
    def redo(self) -> dict[str, Any]:
        operation = self.store.latest_operation(
            "UNDONE", include_internal=False, redo_order=True
        )
        if operation is None:
            raise InboxError("INBOX_REDO_NOT_AVAILABLE")
        removed = []
        for entry in operation["items"]:
            if entry["bound_locator"] and entry["trash_locator"]:  # there was a file: that of a moved paper is cleared
                source = self.path_of(entry["bound_locator"])
                target = self.path_of(entry["trash_locator"])
                io_source = windows_io_path(source)
                io_target = windows_io_path(target)
                if io_source.exists():
                    self._trash_custody(entry['item_id'],source,target,entry.get('content_sha256'))
            self.store.update_item(
                entry["item_id"],
                "ITEM_SOFT_DELETE_REDONE",
                lambda row, trash=entry["trash_locator"]: row.update({"state": "TRASHED", "trash_locator": trash}),
            )
            self._dropped(entry)
            removed.append(entry["item_id"])
        self.store.update_operation(operation["operation_id"], "APPLIED")
        return {"schema_version": "InboxRedoReceipt-v1", "operation_id": operation["operation_id"], "removed_item_ids": removed}

    def refresh(self) -> dict[str, Any]:
        changed = []
        for item in self.store.list_items():
            if item["state"] not in {"QUEUED", "PROCESSING", "ERROR"} or not item.get("bound_locator"):
                continue
            path = windows_io_path(self.path_of(item["bound_locator"]))
            observed = hashlib.sha256(path.read_bytes()).hexdigest().upper() if path.is_file() else None
            if observed is None and self._elsewhere(item.get("content_sha256")):
                continue  # it is fetched when a job of the paper starts
            if observed != item.get("content_sha256"):
                error = InboxError("INBOX_BOUND_FILE_MISSING_OR_CHANGED", retryable=False)
                self._mark_error(item["item_id"], error)
                changed.append(item["item_id"])
            elif item.get("newly_imported"):
                self.store.update_item(item["item_id"], "REFRESH_STABILIZED", lambda row: row.update({"newly_imported": False}))
        return {
            "schema_version": "InboxRefreshReceipt-v1",
            "changed_item_ids": changed,
            "running_snapshots_reset": 0,
            "duplicate_items_created": 0,
            "trash_items_modified": 0,
        }

    def _execution_presentation(self, item):
        state = item["state"]
        if state == "PROCESSING" and item.get("job_id") and self.job_state_provider:
            try:
                job = self.job_state_provider(item["job_id"])
            except Exception:
                return {"display_state": "状态待刷新", "execution_state": "UNKNOWN"}
            control = job.get("control_state")
            if control in {"PAUSED", "PAUSE_REQUESTED"}:
                return {"display_state": "已暂停" if control == "PAUSED" else "暂停中",
                        "execution_state": control}
            if control in {"RUNNING","QUEUED"} and job.get("pause_node_id"):
                from memorive.desktop.current_task.workflow_mapping import Core_NODES
                names={row[1]:row[2] for row in Core_NODES}
                return {"display_state":"已设置暂停点","execution_state":"PAUSE_SCHEDULED",
                        "pause_node_id":job["pause_node_id"],"pause_node_name":names.get(job['pause_node_id'],'指定节点')}
        visible = "QUEUED" if state == "PROCESSING" and item.get("execution_waiting") else state
        return {"display_state": DISPLAY_STATES.get(visible), "execution_state": visible}

    def projection(self, *, batch_mode: bool = False) -> dict[str, Any]:
        visible = [
            item
            for item in self.store.list_items()
            if item["state"] not in {"TRASHED", "HANDED_OFF", "DEDUPLICATED"}
            and (self.include_sample_projection or item.get("source_kind") != "sample")
        ]

        def key(item: Mapping[str, Any]) -> tuple[Any, ...]:
            state = item["state"]
            group = (
                0 if state == "PROCESSING" else
                1 if state == "QUEUED" and item.get("starred") else
                2 if state == "IMPORTING" else
                3 if state == "QUEUED" and item.get("newly_imported") else
                4 if state == "QUEUED" else
                5
            )
            # Just-imported files (group 3) show newest first, so what was added last is on top; the other groups
            # keep queue order, oldest first. Group 3 was once sorted by the time text read backwards, which
            # shuffled every import (DEVELOPING.md, "Inherited behaviour").
            created_at = str(item["created_at"])
            return (group, _newest_first(created_at) if group == 3 else created_at, item["item_id"])

        # A queued file waits for the models when a step of the workflow has none: dispatch would refuse it, the
        # automatic run leaves it waiting, and before v2.00 its card only said "queued". A file already dispatched
        # (a pending intent, still queued while the worker is full) runs with the workflow its intent froze, so it
        # waits for nothing. The workflow is asked once per projection.
        provider = getattr(self, "workflow_snapshot_provider", None)
        waiting: dict[str, Mapping[str, Any]] = {}
        if provider:
            pending = {intent["item_id"] for intent in self.store.list_intents("PENDING")}
            items = [item for item in visible
                     if item["state"] == "QUEUED" and self._uses_workflow(item) and item["item_id"] not in pending]
            if items:
                # The list only shows: when the workflow cannot be read (settings state, local models, document
                # structure), the cards say "queued" as before and dispatch reports the error.
                try:
                    snapshot = provider()
                except Exception as error:  # noqa: BLE001
                    _LOG.warning("inbox projection: workflow snapshot failed (%s)", type(error).__name__)
                    snapshot = {"configuration_ready": True}
                if snapshot.get("configuration_ready") is not True:
                    waiting.update({item["item_id"]: snapshot for item in items})
        cards = []
        for item in sorted(visible, key=key):
            state = item["state"]
            is_refinement = item.get("item_kind") == "SESSION_REFINEMENT"
            asked = item.get("item_kind") == _CARD_ANALYSIS
            selectable = state in {"QUEUED", "ERROR"} and not is_refinement and not asked
            cards.append(
                {
                    "item_id": item["item_id"],
                    "item_kind": item.get("item_kind", "FILE"),
                    "local_projection_id": item.get("local_projection_id"),
                    "selected_profile_ref": item.get("selected_profile_ref"),
                    "message_count": item.get("message_count"),
                    "columns": ["selection_or_star", "name_and_workload", "centered_status", "delete_slot"],
                    "name": "new file" if state == "IMPORTING" else item["source_name"],
                    "state": state,
                    **self._execution_presentation(item),
                    "execution_waiting": bool(item.get('execution_waiting')),
                    "waiting_for_models": item["item_id"] in waiting,
                    "embedding_status": waiting[item["item_id"]].get("embedding_status") if item["item_id"] in waiting else None,
                    "waiting_for_steps": list(waiting[item["item_id"]].get("readiness_blockers") or []) if item["item_id"] in waiting else [],
                    "starred": bool(item.get("starred")),
                    "workload": item.get("workload"),
                    "error": item.get("error"),
                    "delete_visible": (
                        state
                        in (
                            {"QUEUED", "PROCESSING", "ERROR"}
                            if is_refinement
                            else {"QUEUED", "ERROR"}
                        )
                        and not batch_mode
                        and not asked
                    ),
                    **_asked_fields(item),
                    "selectable": selectable if batch_mode else False,
                    "selection_disabled_reason": None if selectable else ("处理中不可批量操作" if state == "PROCESSING" else "导入中不可批量操作"),
                    "preview_mode": "NONE"
                    if item.get("item_kind") in {"SESSION_REFINEMENT", _CARD_ANALYSIS}
                    else "PROPERTY_ONLY"
                    if item.get("extension") in {".docx", ".pptx", ".xlsx"}
                    else "READ_ONLY_PREVIEW",
                    "extension": item.get("extension"),
                    "storage_location": self._storage_location(item),
                    "sample": item.get("source_kind") == "sample",
                    "created_at": item.get("created_at"),
                    "updated_at": item.get("updated_at"),
                }
            )
        history = {
            "undo_available": self.store.latest_operation(
                "APPLIED", include_internal=False
            )
            is not None,
            "redo_available": self.store.latest_operation(
                "UNDONE", include_internal=False, redo_order=True
            )
            is not None,
        }
        return {
            "schema_version": "InboxProjection-v1",
            "route": "inbox",
            "toolbar_order": ["add", "refresh", "batch", "undo", "redo", "queued_count", "auto_run"],
            "sort_control": False,
            "search_control": False,
            "batch_mode": bool(batch_mode),
            "auto_run": self.get_auto_run(),
            "queued_count": sum(1 for item in visible if item['state'] == 'QUEUED' or (item['state'] == 'PROCESSING' and item.get('execution_waiting'))),
            "visible_count": len(cards),
            "cards": cards,
            "processed": self._processed(),
            "history": history,
            "global_capability_block_changes_file_state": False,
        }

    def _outcome(self, job_id: str, *, look_for_files: bool) -> Mapping[str, Any] | None:
        """What became of the task a file was handed to (documents/workflow/outcome.py), from the provider the
        service sets (task_outcome_provider); None when there is none or the task cannot be read."""
        provider = getattr(self, "task_outcome_provider", None)
        if provider is None:
            return None
        try:
            return provider(job_id, look_for_files=look_for_files)
        except Exception as error:  # noqa: BLE001 - the list only shows; the task page reports the error
            _LOG.warning("inbox: outcome of a handed-off task unreadable (%s)", type(error).__name__)
            return None

    def _processed(self, limit: int = 100) -> list[dict[str, Any]]:
        """Files handed to a document task, newest first: the 已处理 list. Their products are looked for only when
        one is opened (item_detail)."""
        handed = [item for item in self.store.list_items()
                  if item["state"] == "HANDED_OFF" and item.get("job_id") and item.get("item_kind", "FILE") == "FILE"
                  and (self.include_sample_projection or item.get("source_kind") != "sample")]
        handed.sort(key=lambda item: (str(item.get("updated_at") or ""), item["item_id"]), reverse=True)
        return [{"item_id": item["item_id"], "name": item["source_name"], "job_id": item["job_id"],
                 "terminal_state": item.get("terminal_state"), "updated_at": item.get("updated_at"),
                 "outcome": self._outcome(item["job_id"], look_for_files=False)}
                for item in handed[:limit]]

    def item_detail(self, item_id: str) -> dict[str, Any]:
        item = self.store.read_item(item_id)
        if item["state"] in {"TRASHED", "DEDUPLICATED"}:
            raise InboxItemUnavailable("INBOX_ITEM_NOT_VISIBLE")
        return {
            "schema_version": "InboxItemDetailProjection-v1",
            "item_id": item["item_id"],
            "name": item["source_name"],
            "state": item["state"],
            **self._execution_presentation(item),
            "execution_waiting": bool(item.get("execution_waiting")),
            "extension": item.get("extension"),
            "bytes": item.get("bytes"),
            "workload": immutable(item.get("workload")),
            "bound_locator": item.get("bound_locator"),
            "content_sha256": item.get("content_sha256"),
            **({"held_elsewhere": immutable(item["held_elsewhere"])} if item.get("held_elsewhere") else {}),
            **({"promoted_from": immutable(item["promoted_from"])} if item.get("promoted_from") else {}),
            "storage_location": self._storage_location(item),
            "source_kind": item.get("source_kind"),
            "item_kind": item.get("item_kind", "FILE"),
            "local_projection_id": item.get("local_projection_id"),
            "source_snapshot_sha256": item.get("source_snapshot_sha256"),
            "language_context": item.get("language_context"),
            "selected_profile_ref": item.get("selected_profile_ref"),
            "message_count": item.get("message_count"),
            "job_id": item.get("job_id"),
            "logic_review_selected":bool(item.get('logic_review_selected',False)),
            **({"outcome": self._outcome(item["job_id"], look_for_files=True)}
               if item["state"] in {"HANDED_OFF", "ERROR"} and item.get("job_id") else {}),
            "review_choice_frozen":bool(item.get('job_id') or self.store.has_pending_intent(item_id)),
            "data_review_bindings":immutable(item.get('data_review_bindings',[])),
            "error": immutable(item.get("error")),
            **_asked_fields(item),
            "sample": item.get("source_kind") == "sample",
            "created_at": item.get("created_at"),
            "updated_at": item.get("updated_at"),
            "preview_mode": "NONE"
            if item.get("item_kind") in {"SESSION_REFINEMENT", _CARD_ANALYSIS}
            else "PROPERTY_ONLY"
            if item.get("extension") in {".docx", ".pptx", ".xlsx"}
            else "READ_ONLY_PREVIEW",
        }

    def request_card_analysis(self, request_id: str, card_ref: Any, source_ref: Any, user_question: Any) -> dict[str, Any]:
        """Ask a question of a delivered card: a task of its own that runs 06 to 08 on that card and its chunks
        (documents/workflow/card_analysis.py request). The window sends its request id, the card and chunks as the
        paper's detail gives them (card_ref, source_ref) and the question as typed. The answer: QUEUED with item_id and
        intent_id (job_id once the worker has started it; item_detail follows it), NOT_READY with the steps that have
        no usable model (nothing is kept), or the first answer again for the same request id."""
        require_identifier(request_id, "request_id")
        requester = getattr(self, "card_analysis_requester", None)
        if requester is None:
            raise InboxError("INBOX_CARD_ANALYSIS_UNAVAILABLE")
        from memorive.documents.workflow.card_analysis import CardAnalysisRefused
        try:
            return requester(request_key="desktop:" + request_id, card_ref=card_ref, source_ref=source_ref,
                             user_question=user_question)
        except CardAnalysisRefused as refused:
            raise InboxError(str(refused)) from None

    def card_analysis_readiness(self) -> dict[str, Any]:
        """Whether a question can be asked of a card now: the same readiness a request gets (no task, no call)."""
        provider = getattr(self, "card_analysis_readiness_provider", None)
        if provider is None:
            raise InboxError("INBOX_CARD_ANALYSIS_UNAVAILABLE")
        return provider()

    def close_session(self) -> dict[str, Any]:
        pending = [item for item in self.store.list_items() if item["state"] == "TRASHED"]
        cleared = self.store.clear_operation_history()
        handoff = []
        for item in pending:
            locator = item.get("trash_locator")
            if not locator:
                continue
            path = self.path_of(locator)
            if windows_io_path(path).exists():
                handoff.append(str(windows_io_path(path)))
        return {
            "schema_version": "InboxSessionCloseReceipt-v1",
            "undo_history_entries_cleared": cleared,
            "recycle_handoff_plan": handoff,
            "system_recycle_calls_performed": 0,
            "permanent_deletes": 0,
        }

    def effect_metrics(self) -> dict[str, Any]:
        return {
            "schema_version": "InboxEffectMetrics-v1",
            "external_network_calls": 0,
            "external_model_calls": 0,
            "provider_calls": 0,
            "production_writes": 0,
            "production_ingestion": 0,
            "route_or_profile_enablements": 0,
            "real_credential_reads": 0,
            "real_credential_writes": 0,
            "permanent_deletes": 0,
            "dispatch_intents": len(self.store.list_intents()),
            "dispatch_external_effects": 0,
            "cost_usd": 0,
            "cost_cny": 0,
        }


__all__ = ["InboxController", "SimulatedCrash"]
