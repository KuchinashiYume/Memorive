"""CoreVerticalWorker: takes the inbox's dispatch intents and runs one job at a time through
executor.py; an interruption leaves the intent pending so the job resumes after a restart. An intent of an
analysis asked of a card (card_analysis.py) runs as a job of its own on the copies of that card and its chunks.
A job that delivered a card registers it as a version of its paper once it has succeeded, and an analysis asked of a
card goes to that card's version (documents/library/card_versions.py).
"""
from __future__ import annotations

import asyncio
import threading
from contextlib import contextmanager
from functools import cached_property
from concurrent.futures import ThreadPoolExecutor
from memorive.platform.errors import VersionConflict
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import time
from typing import Any, Callable, Mapping, Protocol
import uuid

from memorive.platform.folders import MaterialPlaces, ProfileFolderManager, product_locator, product_relative
from memorive.platform.logs.logger import log_error
from memorive.platform.windows_paths import windows_io_path

from memorive.platform.clock import utc_now
from memorive.platform.jobs.contracts import canonical_sha256

from memorive.documents.workflow.contracts import (
    ANALYSIS_FOR_CARD, processing_plan, Core_NODE_IDS, DATA_NODE, node_ids_for, CORE_WORKER_CAPACITY,
    CoreArtifact,
    CoreExecutionContext,
    CoreExecutionResult,
)
from memorive.documents.workflow.task_controls import TaskControlStore
from memorive.documents.workflow import card_analysis
from memorive.documents.library.card_versions import (
    FOLDER as CARD_VERSIONS, PARENT_FILE, CardVersionDamaged, CardVersions, card_version_id, kept_parent)
from memorive.models.calls.ledger import execution_control, ExecutionControlSignal


_SHA256 = re.compile(r"^[A-F0-9]{64}$")


class CoreWorkerInterrupted(RuntimeError):
    """Crash-style interruption: leave the durable intent pending for restart."""


class CoreExecutor(Protocol):
    def execute(
        self,
        context: CoreExecutionContext,
        *,
        completed_node_ids: tuple[str, ...],
        on_node_completed: Callable[[str, int], None],
    ) -> CoreExecutionResult: ...


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.parent / f".{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp"
    encoded = json.dumps(
        dict(value),
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8") + b"\n"
    with temporary.open("xb") as stream:
        stream.write(encoded)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


class _CheckpointStore:
    def __init__(self, run_root: Path, node_ids=Core_NODE_IDS):
        self.node_ids=tuple(node_ids)
        # v2 marks a task with the data-review step, whichever plan it runs.
        self.schema="DesktopCoreCheckpoint-v2" if DATA_NODE in self.node_ids else "DesktopCoreCheckpoint-v1"
        self.path = run_root / "core_checkpoint.json"

    def load(self) -> dict[str, Any]:
        if not self.path.is_file():
            return {
                "schema_version": self.schema,
                "completed_node_ids": [],
                "updated_at": None,
            }
        value = json.loads(self.path.read_text(encoding="utf-8"))
        completed = value.get("completed_node_ids") if isinstance(value, Mapping) else None
        if (
            value.get("schema_version") != self.schema
            or not isinstance(completed, list)
            or any(node_id not in self.node_ids for node_id in completed)
            or completed != list(dict.fromkeys(completed))
        ):
            raise ValueError("Core_CHECKPOINT_INVALID")
        expected_prefix = list(self.node_ids[: len(completed)])
        if completed != expected_prefix:
            raise ValueError("Core_CHECKPOINT_NON_PREFIX")
        return deepcopy(dict(value))

    def complete(self, node_id: str) -> dict[str, Any]:
        current = self.load()
        completed = list(current["completed_node_ids"])
        expected = self.node_ids[len(completed)] if len(completed) < len(self.node_ids) else None
        if node_id != expected:
            if node_id in completed:
                return current
            raise ValueError(f"Core_CHECKPOINT_ORDER_INVALID:{node_id}:{expected}")
        completed.append(node_id)
        updated = {
            "schema_version": self.schema,
            "completed_node_ids": completed,
            "updated_at": utc_now(),
        }
        _atomic_json(self.path, updated)
        return updated

    def initialize_prefix(self, completed_node_ids: tuple[str, ...]) -> dict[str, Any]:
        expected = tuple(self.node_ids[: len(completed_node_ids)])
        if completed_node_ids != expected:
            raise ValueError("Core_CHECKPOINT_PREFIX_INVALID")
        current = self.load()
        observed = tuple(current["completed_node_ids"])
        if observed:
            if observed != completed_node_ids:
                raise ValueError("Core_CHECKPOINT_PREFIX_CONFLICT")
            return current
        updated = {
            "schema_version": self.schema,
            "completed_node_ids": list(completed_node_ids),
            "updated_at": utc_now(),
        }
        _atomic_json(self.path, updated)
        return updated


class CoreVerticalWorker:
    def __init__(
        self,
        *,
        facade: Any,
        inbox: Any,
        profile_root: Path | str,
        workflow_snapshot_provider: Callable[[], Mapping[str, Any]],
        executor: CoreExecutor,
        task_control_store: TaskControlStore | None = None,
    ):
        self.facade = facade
        self.inbox = inbox
        self.profile_root = Path(profile_root).resolve(strict=False)
        self.workflow_snapshot_provider = workflow_snapshot_provider
        self.executor = executor
        self.task_control_store = task_control_store
        self._stop_event = None
        self.places = MaterialPlaces(ProfileFolderManager(self.profile_root).path_for)
        self.card_versions = CardVersions(ProfileFolderManager(self.profile_root).path_for("LIBRARY") / CARD_VERSIONS)
        self.places.jobs.mkdir(parents=True, exist_ok=True)
        self.review_service = None
        self.mover = None  # of papers in other storage locations (documents/storage); service_main.py sets it

    def execution_interrupt(self, job_id: str) -> None:
        """Stop the step that is running when the app is closing or the job left its running states (also used by data review)."""
        if self._stop_event is not None and self._stop_event.is_set():
            raise ExecutionControlSignal('STOPPED')
        state = self.facade.get_job(job_id)['control_state']
        if state not in {'RUNNING', 'PAUSED', 'PAUSE_REQUESTED', 'RESUME_REQUESTED', 'CANCEL_REQUESTED'}:
            raise ExecutionControlSignal(state)

    def execution_checkpoint(self, job_id: str) -> None:
        """Between steps: return while the job runs, wait while it is paused, stop when it was cancelled (also used by data review)."""
        from memorive.platform import progress as node_progress
        while True:
            if self._stop_event is not None and self._stop_event.is_set():
                raise ExecutionControlSignal('STOPPED')
            observed = self.facade.get_job(job_id)
            state = observed['control_state']
            node_progress.control(observed)
            if state == 'RUNNING':
                return
            if state in {'PAUSED', 'PAUSE_REQUESTED', 'RESUME_REQUESTED', 'CANCEL_REQUESTED'}:
                time.sleep(0.1)
                continue
            raise ExecutionControlSignal(state)

    def _cancelled_receipt(self, job_id, item, intent, checkpoint, *, mainline_result=None):
        receipt = {'schema_version':'DesktopCoreExecutionControl-v1',
                   'status':'CANCELLED','job_id':job_id,'item_id':item['item_id'],
                   'completed_node_ids':checkpoint.load()['completed_node_ids'],
                   'artifact_ids':[a.artifact_id for a in mainline_result.artifacts] if mainline_result is not None else [], 'updated_at':utc_now(),
                   'production_ingestion_performed':mainline_result is not None,
                   'mainline_complete':mainline_result is not None,
                   'partial_stage_evidence_preserved':True}
        cancelled, _ = self.inbox.store.update_intent(intent['idempotency_key'], 'CANCELLED', receipt)
        self.inbox.reconcile_core_cancellation(cancelled)
        controls = getattr(self, 'task_control_store', None)
        if controls is not None:
            retry = self.facade.get_job(job_id).get('request', {}).get('core_retry')
            if isinstance(retry, Mapping):
                controls.update_rollback(str(retry['rollback_request_id']),
                                         status='CANCELLED', successor_job_id=job_id)
        _atomic_json(self.places.job(job_id) / 'worker_cancelled_receipt.json', receipt)
        return receipt

    def _reconcile_rollback_lifecycle(self):
        if self.task_control_store is None:
            return
        requests = {r['request_id']:r for r in self.task_control_store.list_rollback_requests()}
        for projection in self.facade.list_jobs()['jobs']:
            job = self.facade.get_job(projection['job_id'])
            retry = job.get('request', {}).get('core_retry')
            if not isinstance(retry, Mapping):
                continue
            request = requests.get(retry.get('rollback_request_id'))
            if not request:
                continue
            state = job['control_state']
            if state in {'CANCELLED', 'SUCCEEDED', 'FAILED'} and request['status'] == 'DISPATCHED':
                self.task_control_store.update_rollback(request['request_id'],
                    status=state, successor_job_id=job['job_id'])
            elif state == 'QUEUED' and not job.get('artifact_bindings') and request['status'] == 'FAILED':
                self._terminal_failure(job['job_id'], 'Core_SUCCESSOR_DISPATCH_FAILED')

    def _prepare_pending_rollback(self) -> dict[str, Any] | None:
        if self.task_control_store is None:
            return None
        request = self.task_control_store.next_rollback_request()
        if request is None:
            return None
        request_id = str(request["request_id"])
        predecessor_job_id = str(request["predecessor_job_id"])
        successor_job_id = None
        try:
            predecessor = self.facade.get_job(predecessor_job_id)
            if predecessor["control_state"] not in {"FAILED", "SUCCEEDED", "CANCELLED"}:
                raise ValueError("Core_ROLLBACK_PREDECESSOR_NOT_TERMINAL")
            node_ids=node_ids_for(predecessor["snapshots"]["workflow_definition"]["content"])
            resume_from = str(request["resume_from_node_id"])
            predecessor_checkpoint = _CheckpointStore(
                self.places.job(predecessor_job_id), node_ids
            ).load()
            completed = tuple(predecessor_checkpoint["completed_node_ids"])
            # A failed node is not in the completed prefix, so a FAILED job may resume at exactly the next node;
            # skipping ahead is refused.
            next_node = node_ids[len(completed)] if len(completed) < len(node_ids) else None
            retry_failed_node = predecessor['control_state'] == 'FAILED' and resume_from == next_node
            if resume_from not in completed and not retry_failed_node:
                raise ValueError("Core_ROLLBACK_NODE_NOT_COMPLETED")
            item = self.inbox.store.read_item(str(request['item_id']))
            head_id = str(item.get('job_id') or '')
            head = self.facade.get_job(head_id)
            if head['control_state'] not in {'FAILED', 'SUCCEEDED', 'CANCELLED'}:
                raise ValueError('Core_ROLLBACK_CURRENT_TASK_NOT_TERMINAL')
            head_input = head.get('request', {}).get('resolved_task_input', {})
            if (head_input.get('item_id') != request['item_id'] or
                    head_input.get('content_sha256') != item.get('content_sha256')):
                raise ValueError('Core_ROLLBACK_CURRENT_INPUT_MISMATCH')
            # An analysis asked of a card reads the card task's products, which its run checks; not the original.
            if self.mover is not None and item.get('item_kind') != card_analysis.ITEM_KIND:
                self.mover.copies.check_reachable(str(item.get('content_sha256') or ''))
            policy = {
                "request_id": f"core-rollback-request-{request_id}",
                "correlation_id": f"core-rollback-{request_id}",
                "resume_from_node_id": resume_from,
                "rollback_request_id": request_id,
                "workflow_config": deepcopy(request["workflow_config"]),
            }
            successor = self.facade.retry_job(
                predecessor_job_id,
                policy,
                f"core-rollback-{request_id}",
            )
            successor_job_id = str(successor["job_id"])
            self.inbox.dispatch_core_successor(
                str(request["item_id"]),
                predecessor_job_id=predecessor_job_id,
                successor_job_id=successor_job_id,
                resume_from_node_id=resume_from,
                idempotency_key=f"core-rollback-{request_id}",
                expected_current_job_id=head_id,
            )
            if self.review_service and self.review_service.store.get(predecessor_job_id):
                self.review_service.store.update(predecessor_job_id,'SUPERSEDED',{'stale':True,'successor_job_id':successor_job_id})
            self.task_control_store.update_rollback(
                request_id,
                status="DISPATCHED",
                successor_job_id=successor_job_id,
            )
            return {
                "status": "DISPATCHED",
                "request_id": request_id,
                "predecessor_job_id": predecessor_job_id,
                "successor_job_id": successor_job_id,
                "resume_from_node_id": resume_from,
            }
        except Exception as error:
            if successor_job_id:
                successor = self.facade.get_job(successor_job_id)
                if successor['control_state'] == 'QUEUED' and not successor.get('artifact_bindings'):
                    self._terminal_failure(successor_job_id, 'Core_SUCCESSOR_DISPATCH_FAILED')
            code = re.sub(r"[^A-Z0-9_:-]", "_", str(error).upper())[:120]
            self.task_control_store.update_rollback(
                request_id,
                status="FAILED",
                successor_job_id=successor_job_id,
                error_code=code or type(error).__name__.upper(),
            )
            return {
                "schema_version": "DesktopCoreRollbackPreparationFailure-v1",
                "status": "ROLLBACK_REQUEST_FAILED",
                "request_id": request_id,
                "predecessor_job_id": predecessor_job_id,
                "reason_code": code or type(error).__name__.upper(),
                "production_ingestion_performed": False,
            }

    def _prepare_successor_run(
        self,
        *,
        job: Mapping[str, Any],
        checkpoint: _CheckpointStore,
        run_root: Path,
    ) -> tuple[tuple[str, ...], dict[str, Any] | None]:
        node_ids=node_ids_for(job["snapshots"]["workflow_definition"]["content"])
        retry = job.get("request", {}).get("core_retry")
        if not isinstance(retry, Mapping):
            return tuple(checkpoint.load()["completed_node_ids"]), None
        resume_from = str(retry.get("resume_from_node_id") or "")
        if resume_from not in node_ids:
            raise ValueError("Core_ROLLBACK_RESUME_NODE_INVALID")
        prefix = tuple(node_ids[: node_ids.index(resume_from)])
        observed = tuple(checkpoint.load()['completed_node_ids'])
        if observed:
            if observed[:len(prefix)] != prefix:
                raise ValueError('Core_ROLLBACK_CHECKPOINT_PREFIX_CONFLICT')
        else:
            checkpoint.initialize_prefix(prefix)
        resume_completed = observed or prefix
        predecessor_job_id = str(retry.get("predecessor_job_id") or "")
        predecessor_stage = self.places.job(predecessor_job_id) / "core_stages"
        successor_stage = run_root / "core_stages"
        required: list[str] = []
        resume_index = node_ids.index(resume_from)
        if resume_index == 0:
            # Pages whose OCR succeeded are paid for. The model bridge uses a page again only for the same
            # source, picture, prompt and model, so a retry with another model reads all of them.
            for page in (self.places.job(predecessor_job_id) / 'model_calls/ocr_pages').glob('*.json'):
                kept = run_root / 'model_calls/ocr_pages' / page.name
                if not kept.exists():
                    _atomic_json(kept, json.loads(page.read_text(encoding='utf-8')))
        # An analysis asked of a card has no card steps: its card is the copy the worker makes before it runs.
        if '03_CARD_DISTILL' in node_ids and resume_index > node_ids.index('03_CARD_DISTILL'):
            predecessor = self.facade.get_job(predecessor_job_id)
            admitted = resume_index > node_ids.index('05_CARD_ADMISSION')
            seed_name = '05_admitted_card' if admitted else '03_card_seed'
            original_seed = predecessor_stage / (seed_name + '.md')
            source = None
            expected_hash = None
            if original_seed.is_file():
                source = original_seed
                seed_binding = predecessor_stage / (seed_name + '_binding.json')
                if seed_binding.is_file():
                    expected_hash = json.loads(seed_binding.read_text(encoding='utf8'))['sha256']
                else:
                    expected_hash = hashlib.sha256(source.read_bytes()).hexdigest().upper()
            else:
                card_bindings = [b for b in predecessor.get('artifact_bindings', []) if b.get('artifact_id') == 'core-card']
                if len(card_bindings) == 1:
                    binding = card_bindings[0]
                    source = self.places.product_file(predecessor_job_id, str(binding.get('locator') or ''))
                    if source is None:
                        raise ValueError('Core_ROLLBACK_CARD_LOCATOR_INVALID')
                    source = source.resolve(strict=True)
                    expected_hash = str(binding['sha256']).upper()
                elif predecessor['control_state'] == 'FAILED':
                    failed_seed = predecessor_stage / '04_card_revision/card_input.snapshot'
                    if admitted:
                        receipt_path = predecessor_stage / '04_05_review_admission.json'
                        receipt = json.loads(receipt_path.read_text(encoding='utf8'))
                        candidates = list((predecessor_stage / '04_card_revision').glob('[[]Card]*.md'))
                        if len(candidates) != 1 or receipt.get('outcome') != 'active':
                            raise ValueError('Core_ROLLBACK_ADMITTED_CARD_MISSING')
                        failed_seed = candidates[0]
                        expected_hash = str(receipt['card_sha256']).upper()
                    if failed_seed.is_file():
                        source = failed_seed
                        expected_hash = expected_hash or hashlib.sha256(source.read_bytes()).hexdigest().upper()
                else:
                    raise ValueError('Core_ROLLBACK_CARD_BINDING_MISSING')
            if source is not None:
                if hashlib.sha256(source.read_bytes()).hexdigest().upper() != expected_hash:
                    raise ValueError('Core_ROLLBACK_CARD_HASH_MISMATCH')
                successor_stage.mkdir(parents=True,exist_ok=True)
                seed = successor_stage / (seed_name + '.md')
                if not seed.exists():
                    shutil.copy2(source,seed)
                if hashlib.sha256(seed.read_bytes()).hexdigest().upper() != expected_hash:
                    raise ValueError('Core_ROLLBACK_CARD_SEED_MISMATCH')
                _atomic_json(successor_stage / (seed_name + '_binding.json'), {
                    'sha256':expected_hash, 'predecessor_job_id':predecessor_job_id,
                    'source_sha256':job['request']['input_hashes']['input']})
        # A basic-card task has no analysis steps, so nothing of them is carried.
        seeds = (("06_CONTEXT_PACK", ["06_context_pack.pkl", "06_context_pack.json"]),
                 ("07_ANALYSIS", ["07_analysis.pkl", "07_analysis.json", "07_analysis.md"]),
                 ("08_JUDGMENT_CROSS_CHECK", ["08_judgment.json"]))
        for node_id, names in seeds:
            if node_id in node_ids and resume_index > node_ids.index(node_id):
                required.extend(names)
        # The admission receipt says how 04 ran; the human review of a basic card and the delivery record read it.
        receipt_name = '04_05_review_admission.json'
        if '05_CARD_ADMISSION' in node_ids and resume_index > node_ids.index('05_CARD_ADMISSION') and (predecessor_stage / receipt_name).is_file():
            required.append(receipt_name)
        if "08_JUDGMENT_CROSS_CHECK" in node_ids and resume_index >= node_ids.index("08_JUDGMENT_CROSS_CHECK"):
            # What 08 already paid for, so a retry does not ask for it again. An analysis asked of a card completes 08
            # only with its revision: a retry from 08 reads its saved check back. The revision is carried when it
            # completed (with the combined check); one sent and not confirmed is sent again only on such a retry, by
            # the user's choice (the task itself, resumed after a stop, waits for its receipt).
            at_check = resume_index == node_ids.index("08_JUDGMENT_CROSS_CHECK")
            asked = processing_plan(job["snapshots"]["workflow_definition"]["content"])["kind"] == ANALYSIS_FOR_CARD
            if at_check and asked and (predecessor_stage / "08_judgment.json").is_file():
                required.append("08_judgment.json")
            revision = predecessor_stage / "08_analysis_revision"
            if (revision / "completed.json").is_file() and (asked or not at_check):
                required.extend(path.relative_to(predecessor_stage).as_posix()
                                for path in sorted(revision.rglob("*")) if path.is_file())
                if (predecessor_stage / "08_final_judgment.json").is_file():
                    required.append("08_final_judgment.json")
        if resume_from == '05_CARD_ADMISSION':
            # Node 04 already completed. Carry its source-bound private review
            # receipt so admission can publish without another model review.
            review_root = predecessor_stage / '04_card_revision'
            reviewed = list(review_root.glob('[[]Card]*.md'))
            if len(reviewed) != 1:
                raise ValueError('Core_ROLLBACK_REVIEW_CARDINALITY')
            receipt = json.loads((predecessor_stage / '04_05_review_admission.json').read_text(encoding='utf8'))
            if receipt.get('outcome') != 'active' or receipt.get('card_sha256') != hashlib.sha256(reviewed[0].read_bytes()).hexdigest().upper():
                raise ValueError('Core_ROLLBACK_REVIEW_HASH_MISMATCH')
            required.extend(['04_05_review_admission.json', '04_card_revision/card_input.snapshot',
                             '04_card_revision/' + reviewed[0].name])
        for name in required:
            source = predecessor_stage / name
            if not source.is_file():
                raise ValueError(f"Core_ROLLBACK_SEED_ARTIFACT_MISSING:{name}")
            destination = successor_stage / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            if not destination.is_file():
                shutil.copy2(source, destination)
            if hashlib.sha256(destination.read_bytes()).digest() != hashlib.sha256(source.read_bytes()).digest():
                raise ValueError(f'Core_ROLLBACK_SEED_HASH_MISMATCH:{name}')
        return resume_completed, deepcopy(dict(retry))

    @staticmethod
    def _profile_snapshot(
        *, input_sha256: str, settings_sha256: str, created_at: str
    ) -> dict[str, Any]:
        return {
            "profile_id": f"desktop-workflow-core-{settings_sha256[:16].lower()}",
            "role": "core_vertical_pipeline",
            "capability_revision": "Desktop_Core_VERTICAL_Capabilities_SUCCESSOR_V2",
            "config_revision": settings_sha256,
            "config_sha256": settings_sha256,
            "credential_refs": [],
            "execution_channel": "Desktop_DESKTOP_Core_BRIDGE",
            "fallback_policy": "FAIL_CLOSED",
            "resource_policy": {"single_writer_per_paper": True},
            "budget_policy": {"local_model_call_limit": None},
            "egress_policy": "PER_NODE_SAVED_PROFILE_ONLY",
            "data_classification": "USER_DOCUMENT",
            "module_revisions": {
                "M01": "Core_SNAPSHOT",
                "M02": "Core_SNAPSHOT",
                "M03": "Core_SNAPSHOT",
                "M04": "Core_SNAPSHOT",
                "M06": "Core_SNAPSHOT",
                "M08": "Core_SNAPSHOT",
                "M09": "Core_SNAPSHOT_PLUS_Desktop_BINDING",
                "RUNTIME_LOG": "Core_SNAPSHOT",
                "LONG_DOCUMENT": "CURRENT_FORMAL_SEGMENTED_DISTILL_SUCCESSOR",
            },
            "source_hashes": {"input": input_sha256},
            # The Inbox item's immutable creation timestamp keeps the complete
            # start_job request byte-identical across process restarts.
            "created_at": created_at,
            "resolver_revision": "Desktop_SETTINGS_V5_BINDING_V1",
        }

    def _request(
        self,
        item: Mapping[str, Any],
        snapshot: Mapping[str, Any],
        asked: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """The start request of an item's job. asked: the frozen input of an analysis asked of a card, kept in the
        job's resolved_task_input (card_analysis.py)."""
        settings_sha256 = str(snapshot.get("settings_sha256") or "").upper()
        input_sha256 = str(item.get("content_sha256") or "").upper()
        if (
            snapshot.get("configuration_ready") is not True
            or not _SHA256.fullmatch(settings_sha256)
            or not _SHA256.fullmatch(input_sha256)
            or not isinstance(snapshot.get("workflow_definition"), Mapping)
            or not isinstance(snapshot.get("workflow_config"), Mapping)
        ):
            raise ValueError("Core_WORKFLOW_SNAPSHOT_NOT_READY")
        item_id = str(item["item_id"])
        return {
            "contract_revision": "1.0",
            "request_id": f"core-request-{item_id}",
            "correlation_id": f"inbox-{item_id}",
            "job_type": "memorive-core",
            "payload_ref": f"inbox:{item_id}",
            "input_hashes": {"input": input_sha256},
            "profile_snapshot": self._profile_snapshot(
                input_sha256=input_sha256,
                settings_sha256=settings_sha256,
                created_at=str(item.get("created_at") or ""),
            ),
            "capabilities": [
                {
                    "capability_id": "core-vertical-pipeline",
                    "requirement": "required",
                    "availability": "ready",
                    "qualification": "qualified",
                    "effective_enabled": True,
                    "reason_code": "NONE",
                    "required_action": "none",
                }
            ],
            "pause_supported": True,
            "resolved_task_input": {
                "classification": "USER_DOCUMENT",
                "item_id": item_id,
                "display_name": str(item.get("source_name") or item_id),
                "content_sha256": input_sha256,
                "bound_locator": str(item.get("bound_locator") or ""),
                **({"held_elsewhere": deepcopy(dict(item["held_elsewhere"]))} if item.get("held_elsewhere") else {}),
                **({"card_analysis": deepcopy(dict(asked))} if asked else {}),
                # A research attachment taken into the library: which one, in which project, at which sha256.
                **({"promoted_from": deepcopy(dict(item["promoted_from"]))} if item.get("promoted_from") else {}),
            },
            "workflow_definition": deepcopy(snapshot["workflow_definition"]),
            "workflow_config": deepcopy(snapshot["workflow_config"]),
        }

    def source_path(self, item: Mapping[str, Any]) -> Path:
        """The inbox file of an item, checked against its recorded hash (also used by data review). A paper whose
        original stays in Zotero or Obsidian gets its inbox copy again from there for a run after its first."""
        path = self.inbox.path_of(str(item.get("bound_locator") or ""))
        if not path.is_file() and item.get("held_elsewhere"):
            self._copy_from_elsewhere(item["held_elsewhere"], path)
        if not path.is_file():
            raise ValueError("Core_BOUND_SOURCE_MISSING")
        observed = hashlib.sha256(path.read_bytes()).hexdigest().upper()
        if observed != str(item.get("content_sha256") or "").upper():
            raise ValueError("Core_BOUND_SOURCE_HASH_MISMATCH")
        return path

    @staticmethod
    def _copy_from_elsewhere(held: Mapping[str, Any], path: Path) -> None:
        from memorive.documents.storage import external
        found, original = external.where(held)
        if found != external.PRESENT:
            # Missing: only the text memo kept is left. Changed: a new version, processed again only if the user says so.
            raise ValueError("Core_EXTERNAL_SOURCE_MISSING" if found == external.MISSING else "Core_EXTERNAL_SOURCE_CHANGED")
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
        try:
            shutil.copyfile(windows_io_path(original), windows_io_path(temporary))
            # An external sync can change the attachment after the locator returns.
            # Keep failed restores out of the inbox so a later attempt can fetch it again.
            from memorive.documents.storage.files import sha256_of
            if sha256_of(windows_io_path(temporary)) != str(held["sha256"]).upper():
                raise ValueError("Core_BOUND_SOURCE_HASH_MISMATCH")
            os.replace(windows_io_path(temporary), windows_io_path(path))
        finally:
            if temporary.exists():
                temporary.unlink()

    def _release_held_elsewhere(self, item: Mapping[str, Any]) -> None:
        """A paper whose original stays in Zotero or Obsidian keeps no copy once its job has succeeded: the inbox's
        goes, unless the app's file is no longer the one processed, or the same PDF was also given to memo itself."""
        from memorive.documents.storage import external
        from memorive.documents.storage.files import remove_file, sha256_of
        held = item.get("held_elsewhere")
        if not held:
            return
        sha256 = str(item.get("content_sha256") or "").upper()
        if any(not row.get("held_elsewhere") for row in self.inbox.store.active_content_items(sha256, exclude_item_id=item["item_id"])):
            return
        path = self.inbox.path_of(str(item.get("bound_locator") or ""))
        if not path.is_file():
            return
        original = windows_io_path(Path(held["path"]))
        try:
            if not original.is_file():
                state, located = external.where(held)
                if state != external.PRESENT:
                    return
                original = windows_io_path(located)
            # A synced replacement can keep both size and modification time. A listing's
            # cached digest cannot establish that the processed original still exists.
            if sha256_of(original) != sha256:
                return
        except OSError:  # The external drive or file became unavailable during the check.
            return
        remove_file(path)

    def bind_artifact(self, context: CoreExecutionContext, artifact: CoreArtifact) -> None:
        """Record a file a step wrote in the job folder as the job's artifact, checked against its hash (also used by data review)."""
        path = Path(artifact.path).resolve(strict=True)
        root = context.artifact_root.resolve(strict=True)
        if not path.is_file() or not path.is_relative_to(root):
            raise ValueError("Core_ARTIFACT_OUTSIDE_JOB_ROOT")
        observed = hashlib.sha256(path.read_bytes()).hexdigest().upper()
        if observed != artifact.sha256.upper() or not _SHA256.fullmatch(observed):
            raise ValueError("Core_ARTIFACT_HASH_MISMATCH")
        relative = path.relative_to(root).as_posix()
        locator = product_locator(context.job_id, relative)
        for attempt in range(12):
            job=self.facade.get_job(context.job_id)
            existing={row['artifact_id']:row for row in job.get('artifact_bindings',[])}
            if artifact.artifact_id in existing:
                row=existing[artifact.artifact_id]
                if row.get('sha256')!=observed or row.get('locator')!=locator:
                    raise ValueError('Core_ARTIFACT_REPLAY_CONFLICT')
                return
            try:
                self.facade.bind_artifact(context.job_id,expected_version=job['version'],artifact_id=artifact.artifact_id,locator=locator,sha256=observed)
                return
            except VersionConflict:
                if attempt==11:
                    raise


    def _terminal_failure(self, job_id: str, reason_code: str) -> None:
        job = self.facade.get_job(job_id)
        if job['control_state'] == 'QUEUED' and not job.get('artifact_bindings'):
            # No executor has run this orphan. Use the lifecycle's queued
            # cancellation edge; a queued job cannot transition to FAILED.
            self.facade.cancel_job(job_id, expected_version=job['version'],
                                   idempotency_key='core-dispatch-failed:'+job_id)
            return
        if job["control_state"] not in {"FAILED", "CANCELLED", "SUCCEEDED"}:
            self.facade.transition(
                job_id,
                job["version"],
                "FAILED",
                f"Core_FAILED:{reason_code}",
            )

    @cached_property
    def _dispatch_state(self):
        return {'lock': threading.Lock(), 'intents': set(), 'sources': set()}

    def run_pending_once(self) -> dict[str, Any]:
        if self.review_service:
            review_job=self.review_service.claim()
            if review_job:
                return self.review_service.run_claimed(review_job)
        with self._dispatch_state['lock']:
            claimed = self._claim_pending_intent()
        if isinstance(claimed, dict):
            return claimed
        intent, item = claimed
        try:
            return self._run_intent(intent, item)
        except VersionConflict:
            # A control change between queue claim and mark_running is not a
            # provider failure. No model operation has been replayed here.
            return {'status': 'CONTROL_CHANGED', 'item_id': item['item_id']}
        except (ExecutionControlSignal, CoreWorkerInterrupted):
            raise
        except Exception as error:
            # Preparation failures must be visible and must not kill the whole
            # queue. Execution failures already produce per-job receipts below.
            # A refusal of ours (a resume whose kept files are gone, say) keeps its code, so the task says why.
            refusal = str(error) if str(error).startswith('Core_') else None
            receipt = {'status':'FAILED', 'item_id':item['item_id'],
                       'error_type':type(error).__name__, 'reason_code':'Core_DISPATCH_FAILED',
                       'root_reason_code':refusal,
                       'updated_at':utc_now(), 'production_ingestion_performed':False}
            self.inbox.store.update_intent(intent['idempotency_key'], 'FAILED', receipt)
            _atomic_json(self.places.jobs / ('dispatch_failure_'+str(intent['intent_id'])+'.json'), receipt)
            params = intent.get('params') if isinstance(intent.get('params'), Mapping) else {}
            bound = params.get('successor_job_id') or self.inbox.store.read_item(item['item_id']).get('job_id')
            if bound:
                self._terminal_failure(bound, 'Core_DISPATCH_FAILED:'+(refusal or type(error).__name__))
            # Without this the file stayed queued in the inbox, though nothing would run it.
            self.inbox.record_dispatch_failure(item['item_id'], refusal or 'Core_DISPATCH_FAILED', job_id=bound or None)
            return receipt
        finally:
            with self._dispatch_state['lock']:
                self._dispatch_state['intents'].discard(str(intent['intent_id']))
                self._dispatch_state['sources'].discard(str(item.get('content_sha256') or item['item_id']))
            if self.mover is not None:
                self.mover.job_ended(str(item.get('content_sha256') or ''))

    @contextmanager
    def paper_at_rest(self, sha256: str):
        """Keep the jobs of a paper from starting while its files are moved. Yields False, and keeps nothing, if one
        is at work or about to start."""
        with self._dispatch_state['lock']:
            waiting = (self.inbox.store.read_item(str(intent.get('item_id') or '')) for intent in self.inbox.store.list_intents('PENDING'))
            free = sha256 not in self._dispatch_state['sources'] and all(item.get('content_sha256') != sha256 for item in waiting)
            if free:
                self._dispatch_state['sources'].add(sha256)
        try:
            yield free
        finally:
            if free:
                with self._dispatch_state['lock']:
                    self._dispatch_state['sources'].discard(sha256)

    def _claim_pending_intent(self):
        rollback_preparation = self._prepare_pending_rollback()
        if rollback_preparation is not None and rollback_preparation.get("status") == "ROLLBACK_REQUEST_FAILED":
            return rollback_preparation
        pending: list[tuple[Mapping[str, Any], Mapping[str, Any]]] = []
        skipped_non_core = 0
        for intent in self.inbox.store.list_intents("PENDING"):
            item = self.inbox.store.read_item(str(intent.get("item_id") or ""))
            # The Inbox outbox is shared with session refinement and historical
            # fixture samples.  The document worker must never consume either
            # class when a profile later starts in production mode.
            if (
                item.get("item_kind") == "SESSION_REFINEMENT"
                or item.get("source_kind") not in {"picker", "drop", card_analysis.SOURCE_KIND}
            ):
                skipped_non_core += 1
                continue
            if self.review_service and item.get('job_id') and self.review_service.blocks_main_claim(item['job_id']):
                continue
            identity = str(intent['intent_id'])
            source = str(item.get('content_sha256') or item['item_id'])
            if identity not in self._dispatch_state['intents'] and source not in self._dispatch_state['sources']:
                pending.append((intent, item))
        if not pending:
            return {
                "schema_version": "DesktopCoreWorkerReceipt-v1",
                "status": "IDLE",
                "production_ingestion_performed": False,
                "skipped_non_core_intent_count": skipped_non_core,
            }
        intent, item = pending[0]
        self._dispatch_state['intents'].add(str(intent['intent_id']))
        self._dispatch_state['sources'].add(str(item.get('content_sha256') or item['item_id']))
        return intent, item

    def _run_intent(self, intent, item) -> dict[str, Any]:
        intent_params = intent.get("params") if isinstance(intent.get("params"), Mapping) else {}
        successor_intent = intent_params.get("effect") == "RETRY_Core_FROM_COMPLETED_NODE"
        if not successor_intent and item.get('job_id'):
            try:
                prior = self.facade.lookup_start_by_idempotency_key(intent['idempotency_key'])
            except ValueError as error:
                if 'START_IDEMPOTENCY_KEY_NOT_FOUND' not in str(error):
                    raise
                prior = None
            bound_id = str(item['job_id'])
            if not prior or prior.get('job_id') != bound_id:
                orphan_id = prior.get('job_id') if prior else None
                if orphan_id:
                    orphan = self.facade.get_job(orphan_id)
                    if orphan['control_state'] == 'QUEUED' and not orphan.get('artifact_bindings'):
                        self.facade.cancel_job(orphan_id, expected_version=orphan['version'],
                                              idempotency_key='deduplicate:'+intent['intent_id'])
                    elif orphan['control_state'] not in {'CANCELLED','FAILED'}:
                        raise ValueError('INBOX_DUPLICATE_JOB_ALREADY_EXECUTED')
                receipt = {'status':'DUPLICATE_DISPATCH_RECONCILED','job_id':bound_id,
                           'duplicate_job_id':orphan_id,'production_ingestion_performed':False}
                self.inbox.store.update_intent(intent['idempotency_key'], 'CANCELLED', receipt)
                return receipt
        if successor_intent:
            job_id = str(intent_params.get("successor_job_id") or "")
            job = self.facade.get_job(job_id)
        else:
            frozen=intent_params.get('workflow_snapshot')
            if frozen is None:
                # COMPATIBILITY (兼容): a start saved without its workflow binds once; restart uses the facade's
                # prior snapshots.
                try:
                    prior=self.facade.lookup_start_by_idempotency_key(intent['idempotency_key'])
                except ValueError:
                    prior=None
                if prior:
                    previous=self.facade.get_job(prior['job_id'])
                    frozen={**self.workflow_snapshot_provider(), 'configuration_ready':True,
                        'workflow_definition':previous['snapshots']['workflow_definition']['content'],
                        'workflow_config':previous['snapshots']['workflow_config']['content']}
                    frozen['settings_sha256']=previous['request']['profile_snapshot']['config_sha256']
            # COMPATIBILITY (兼容): an intent saved without its workflow is from before plans; it takes the plan the settings give now.
            snapshot = deepcopy(dict(frozen or self.workflow_snapshot_provider()))
            if intent_params.get('literature_review') is not None:
                snapshot['workflow_config']['literature_review']=deepcopy(intent_params['literature_review'])
            request = self._request(item, snapshot, intent_params.get('card_analysis'))
            handle = self.facade.start_job(request, intent["idempotency_key"])
            job_id = str(handle["job_id"])
            self.inbox.bind_core_job(item["item_id"], job_id=job_id)
            job = self.facade.get_job(job_id)
        if job["control_state"] == "SUCCEEDED":
            # The app stopped after the job was marked succeeded and before the inbox receipt: finish the
            # wrap-up from the job's record, without running anything again.
            return self._finish_succeeded(job, item, intent, self.places.job(job_id))
        asked = (job.get("snapshots", {}).get("resolved_task_input", {}).get("content") or {}).get("card_analysis")
        if asked:
            # No original is read: the card and the chunks are copied from the card task's products when it runs.
            source_path = self.places.job(job_id) / "core_stages" / card_analysis.INPUT_FOLDER
        elif job["control_state"] != "CANCELLED":
            if self.mover is not None:
                self.mover.copies.fetch(str(item.get('content_sha256') or ''))
            source_path = self.source_path(item)
        if job["control_state"] == "QUEUED":
            status = self.facade.mark_running(job_id, expected_version=job["version"])
            status = self.facade.set_safe_checkpoint(
                job_id,
                expected_version=status["observed_version"],
                safe=True,
            )
            job = self.facade.get_job(job_id)
        elif job["control_state"] not in {"RUNNING", "PAUSED", "CANCELLED"}:
            raise ValueError(f"Core_JOB_NOT_RUNNABLE:{job['control_state']}")

        run_root = self.places.job(job_id)
        artifact_root = self.places.products(job_id)
        artifact_root.mkdir(parents=True, exist_ok=True)
        definition=job['snapshots']['workflow_definition']['content']
        node_ids=node_ids_for(definition)
        checkpoint = _CheckpointStore(run_root,node_ids)
        if self.task_control_store is not None:
            self.task_control_store.bind_topology(job_id,definition)
        if job['control_state'] == 'CANCELLED':
            return self._cancelled_receipt(job_id, item, intent, checkpoint)
        if not asked:
            self._note_card_parent(run_root, str(item["content_sha256"]).upper())
        completed, retry_metadata = self._prepare_successor_run(
            job=job,
            checkpoint=checkpoint,
            run_root=run_root,
        )
        if self.task_control_store is not None:
            for node_id in completed:
                self.task_control_store.mark_started(job_id, node_id)
        context = CoreExecutionContext(
            job_id=job_id,
            attempt_id=job["attempt_id"],
            item_id=str(item["item_id"]),
            source_path=source_path,
            source_name=str(item.get("source_name") or source_path.name),
            source_sha256=str(item["content_sha256"]).upper(),
            run_root=run_root,
            artifact_root=artifact_root,
            workflow_definition=job["snapshots"]["workflow_definition"]["content"],
            workflow_config=job["snapshots"]["workflow_config"]["content"],
            held_elsewhere=item.get("held_elsewhere"),
            card_analysis=asked,
        )

        if self.review_service and DATA_NODE in node_ids:
            self.review_service.register(context)

        def on_activity(state: str, node_id: str | None = None) -> None:
            # PAUSED_BEFORE runs under the pause-point transaction. Never wait
            # for resume there: the resume operation needs the same lock.
            if state != 'PAUSED_BEFORE':
                self.execution_checkpoint(job_id)
            else:
                self.execution_interrupt(job_id)
            done = len(checkpoint.load()['completed_node_ids'])
            current = node_id or node_ids[min(done, len(node_ids)-1)]
            from memorive.platform import progress as node_progress
            node_progress.activity(state, current)
            if state == 'PAUSED_BEFORE':
                self.facade.record_progress(job_id,completed_units=done,total_units=len(node_ids),
                    phase_code='WAITING_'+current,phase_label=current,
                    last_checkpoint_ref=f'core-checkpoint:{job_id}')
                for attempt in range(3):
                    fresh = self.facade.get_job(job_id)
                    if fresh['control_state'] == 'PAUSED':
                        return
                    try:
                        self.facade.pause_job(job_id,expected_version=fresh['version'],
                            idempotency_key=f'node-pause-{job_id}-{current}-{fresh["version"]}')
                        return
                    except Exception as error:
                        if attempt == 2 or getattr(error,'code',str(error)) != 'EXPECTED_VERSION_CONFLICT':
                            raise
                return
            self.facade.record_progress(
                job_id, completed_units=done, total_units=len(node_ids),
                phase_code=('WAITING_' if state == 'WAITING' else '') + current,
                phase_label=current, last_checkpoint_ref=f'core-checkpoint:{job_id}',
            )
            self.inbox.store.update_item(item['item_id'], 'EXECUTION_ACTIVITY',
                lambda row: row.update(execution_waiting=state == 'WAITING'))

        def on_node_completed(node_id: str, completed_units: int) -> None:
            self.execution_checkpoint(job_id)
            if node_id not in node_ids:
                raise ValueError("Core_PROGRESS_NODE_UNKNOWN")
            expected_units = node_ids.index(node_id) + 1
            if completed_units != expected_units:
                raise ValueError("Core_PROGRESS_UNIT_MISMATCH")
            if self.task_control_store is not None:
                self.task_control_store.mark_started(job_id, node_id)
            state = checkpoint.complete(node_id)
            from memorive.platform import progress as node_progress
            node_progress.activity('CLOSED', node_id)
            self.facade.record_progress(
                job_id,
                completed_units=len(state["completed_node_ids"]),
                total_units=len(node_ids),
                phase_code=node_id,
                phase_label=node_id,
                last_checkpoint_ref=f"core-checkpoint:{job_id}",
            )

        delivering = False
        try:
            from memorive.models.scheduling import activity_scope
            from memorive.platform.progress import session_scope, facade_session
            with execution_control(lambda: self.execution_checkpoint(job_id),
                                   interrupt=lambda: self.execution_interrupt(job_id)), activity_scope(on_activity), session_scope(facade_session(self.facade, job_id, job['attempt_id'])):
                on_activity('WAITING')
                self.execution_checkpoint(job_id)
                if asked:
                    # The card task's products may have moved, gone offline or changed since the request: the
                    # task then fails at its first step with the reason, and can be retried once they are back.
                    card_analysis.stage_input(self.places, asked, run_root / "core_stages")
                result = self.review_service.restore_result(job_id) if self.review_service else None
                if result is None:
                    result = self.executor.execute(
                        context, completed_node_ids=completed, on_node_completed=on_node_completed,
                    )
            self.execution_checkpoint(job_id)
            if not isinstance(result, CoreExecutionResult):
                raise ValueError("Core_EXECUTOR_RESULT_INVALID")
            final_checkpoint = checkpoint.load()
            if tuple(final_checkpoint["completed_node_ids"]) != node_ids:
                raise ValueError("Core_EXECUTOR_INCOMPLETE")
            delivering = True
            for artifact in result.artifacts:
                self.execution_checkpoint(job_id)
                self.bind_artifact(context, artifact)
            self.execution_checkpoint(job_id)
            if self.review_service and DATA_NODE in node_ids:
                if not self.review_service.mainline_done(context,result):
                    return {'status':'WAITING_REVIEW','job_id':job_id,'mainline_complete':True,'production_ingestion_performed':True}
                review=self.review_service.store.get(job_id)
                if review['logic_state']=='CANCELLED':
                    current=self.facade.get_job(job_id)
                    self.facade.cancel_job(job_id,expected_version=current['version'],idempotency_key='review-cancel:'+job_id)
                    return self._cancelled_receipt(job_id,item,intent,checkpoint,mainline_result=result)
            # The run's statistics go into the job folder before the job is marked succeeded, so a restart
            # between that mark and the inbox receipt finishes from this record (_finish_succeeded).
            _atomic_json(run_root / "worker_result.json", {
                "schema_version": "DesktopCoreWorkerResult-v1",
                "job_id": job_id,
                "completed_node_ids": list(final_checkpoint["completed_node_ids"]),
                "artifact_ids": [row.artifact_id for row in result.artifacts],
                "metrics": deepcopy(dict(result.metrics)),
            })
            job = self.facade.get_job(job_id)
            if job["control_state"] != "SUCCEEDED":
                self.facade.transition(
                    job_id,
                    job["version"],
                    "SUCCEEDED",
                    "Core_VERTICAL_PIPELINE_SUCCEEDED",
                )
            return self._finish_succeeded(job, item, intent, run_root)
        except ExecutionControlSignal as signal:
            if signal.state == 'CANCELLED':
                return self._cancelled_receipt(job_id, item, intent, checkpoint)
            if signal.state == 'STOPPED':
                return {'status':'STOPPED','job_id':job_id,'durable_intent':'PENDING'}
            raise CoreWorkerInterrupted('Core_EXECUTION_STATE_'+signal.state)
        except CoreWorkerInterrupted:
            raise
        except Exception as error:
            failed_checkpoint = checkpoint.load()
            if self.facade.get_job(job_id)['control_state'] == 'CANCELLED':
                return self._cancelled_receipt(job_id, item, intent, checkpoint)
            failed_completed = tuple(failed_checkpoint["completed_node_ids"])
            # Delivery is listing, copying and binding the products. When every step of the plan is done, a
            # failure there belongs to no step: it is retried from the human review (09), which reads the saved
            # card or analysis.
            delivery = getattr(error, "failure_stage", None) == "delivery" or delivering
            failed_node_id = (
                node_ids[len(failed_completed)] if len(failed_completed) < len(node_ids) else None
            )
            self.facade.record_progress(
                job_id,
                completed_units=len(failed_completed),
                total_units=len(node_ids),
                phase_code=failed_node_id or "DELIVERY",
                phase_label=failed_node_id or "DELIVERY",
                last_checkpoint_ref=f"core-checkpoint:{job_id}",
            )
            code = re.sub(r"[^A-Z0-9_:-]", "_", str(error).upper())[:120]
            code = code or type(error).__name__.upper()
            root_reason_code = getattr(error, "root_reason_code", None) or code
            caused_by = getattr(error, "caused_by", None)
            self._terminal_failure(job_id, code)
            self.inbox.record_dispatch_receipt(
                intent["idempotency_key"],
                succeeded=False,
                terminal=True,
                reason_code=code,
                production_ingestion_performed=True,
                job_id=job_id,
                terminal_receipt=self.facade.get_terminal_receipt(job_id),
            )
            failure = {
                "schema_version": "DesktopCoreWorkerFailure-v1",
                "status": "FAILED",
                "job_id": job_id,
                "item_id": item["item_id"],
                "reason_code": code,
                "root_reason_code": root_reason_code,
                "caused_by": caused_by,
                "error_type": type(error).__name__,
                "error_node_id": failed_node_id,
                "failure_stage": "delivery" if delivery else "node",
                "completed_node_ids": list(failed_completed),
                "production_ingestion_performed": True,
                "updated_at": utc_now(),
            }
            if isinstance(retry_metadata, Mapping) and self.task_control_store is not None:
                self.task_control_store.update_rollback(
                    str(retry_metadata["rollback_request_id"]),
                    status="FAILED",
                    successor_job_id=job_id,
                    error_code=code,
                )
            _atomic_json(run_root / "worker_failure_receipt.json", failure)
            return failure

    def _finish_succeeded(self, job: Mapping[str, Any], item: Mapping[str, Any], intent: Mapping[str, Any],
                          run_root: Path) -> dict[str, Any]:
        """Wrap up a job marked succeeded: drop the inbox copy of a paper held elsewhere, record the inbox receipt,
        register the card version (_register_card_version) and write the worker receipt. Reads the run's statistics
        from worker_result.json in the job folder, so a restart that finds the job already succeeded finishes the
        same way."""
        job_id = str(job["job_id"])
        saved = run_root / "worker_result.json"
        if saved.is_file():
            finished = json.loads(saved.read_text(encoding="utf-8"))
        else:
            # COMPATIBILITY (兼容): a job an earlier version marked succeeded has no result record; its statistics
            # are lost, the rest is in the job.
            node_ids = node_ids_for(job["snapshots"]["workflow_definition"]["content"])
            finished = {"completed_node_ids": list(_CheckpointStore(run_root, node_ids).load()["completed_node_ids"]),
                        "artifact_ids": [row["artifact_id"] for row in job.get("artifact_bindings", [])],
                        "metrics": {}}
        retry = job.get("request", {}).get("core_retry")
        retry = retry if isinstance(retry, Mapping) else None
        # Before the inbox receipt: a restart that stops it leaves the intent pending, and the wrap-up runs again.
        registration = self._register_card_version(job, finished, run_root)
        self._release_held_elsewhere(item)
        terminal = self.facade.get_terminal_receipt(job_id)
        inbox_receipt = self.inbox.record_dispatch_receipt(
            intent["idempotency_key"],
            succeeded=True,
            terminal=True,
            reason_code="NONE",
            production_ingestion_performed=True,
            job_id=job_id,
            terminal_receipt=terminal,
        )
        receipt = {
            "schema_version": "DesktopCoreWorkerReceipt-v1",
            "status": "SUCCEEDED",
            "job_id": job_id,
            "item_id": item["item_id"],
            "completed_node_ids": finished["completed_node_ids"],
            "artifact_ids": finished["artifact_ids"],
            "metrics": finished["metrics"],
            "terminal_receipt_sha256": terminal["receipt_sha256"],
            "inbox_intent_state": inbox_receipt["intent"]["state"],
            "production_ingestion_performed": True,
            "predecessor_job_id": retry.get("predecessor_job_id") if retry else None,
            "resume_from_node_id": retry.get("resume_from_node_id") if retry else None,
            **registration,
        }
        if retry and self.task_control_store is not None:
            self.task_control_store.update_rollback(
                str(retry["rollback_request_id"]),
                status="SUCCEEDED",
                successor_job_id=job_id,
            )
        _atomic_json(run_root / "worker_terminal_receipt.json", receipt)
        return receipt

    def _note_card_parent(self, run_root: Path, source_sha256: str) -> None:
        """Keeps, once per job, the card version of the paper that is current when the job starts: the parent of
        the version the job's card is registered as, even when another card of the paper is registered while this
        job runs or waits for its review. A paper whose list cannot be read leaves nothing kept; the version current
        when the card is registered is then its parent."""
        path = run_root / PARENT_FILE
        if path.is_file():
            return
        try:
            paper = self.card_versions.list_versions(source_sha256) or {}
        except CardVersionDamaged:
            return
        _atomic_json(path, {"schema_version": "DesktopCardVersionParent-v1", "source_sha256": source_sha256,
                            "parent_card_version_id": (paper.get("current") or {}).get("card_version_id")})

    def _register_card_version(self, job: Mapping[str, Any], finished: Mapping[str, Any],
                               run_root: Path) -> dict[str, Any]:
        """Registers the card the job delivered as a version of its paper, with the chunks it was made from and the
        parent kept when the job started, and makes it the current version; an analysis asked of a card goes to
        that card's version instead. A card registered before (the wrap-up run again after a restart) stays as it
        was registered. The job has succeeded by now: a registration that fails does not change that and runs no
        model again. It is noted in the receipt and the log as pending recovery, and the library registers the card
        when the person refreshes it (product_controller.py register_card_versions). Returns what the worker
        receipt says of it: entry_registration "registered" with the version, or "pending_recovery" with why and
        how it is retried; nothing for a job whose result names no card (an earlier version's)."""
        metrics = finished.get("metrics") if isinstance(finished.get("metrics"), Mapping) else {}
        card_ref = metrics.get("card_ref")
        if not isinstance(card_ref, Mapping):
            return {}
        job_id = str(job["job_id"])
        try:
            if metrics.get("plan_kind") == ANALYSIS_FOR_CARD:
                if not self.card_versions.add_analyses(card_ref, metrics.get("analysis_versions") or []):
                    raise ValueError("CARD_VERSION_NOT_REGISTERED")
                return {"entry_registration": "registered",
                        "card_version": {"card_version_id": card_version_id(card_ref)}}
            card, chunks, chunks_ref = self._delivered_card(job)
            kept, parent = kept_parent(run_root)
            if not kept:  # COMPATIBILITY (兼容): a job started before card versions were kept
                paper = self.card_versions.list_versions(str(card_ref["source_sha256"])) or {}
                parent = (paper.get("current") or {}).get("card_version_id")
            done = self.card_versions.register(card_ref, card, chunks, chunks_ref=chunks_ref, parent=parent,
                                               analysis_versions=metrics.get("analysis_versions") or [])
            return {"entry_registration": "registered",
                    "card_version": {"card_version_id": done["card_version_id"], "revision": done["revision"]}}
        except Exception as error:  # noqa: BLE001 -- whatever stopped it, the job stays succeeded
            # A code of ours as it is; any other error by its type, so no path goes into the receipt.
            code = getattr(error, "code", None) or (
                str(error) if re.fullmatch(r"[A-Za-z0-9_:-]{1,120}", str(error)) else type(error).__name__)
            log_error("CARD_VERSIONS", "制卡成功，条目登记待恢复",
                      context={"step": "worker/登记卡片版本", "error": code, "job_id": job_id,
                               "source_sha256": str(card_ref.get("source_sha256"))})
            return {"entry_registration": "pending_recovery",
                    "entry_registration_retry": {"reason_code": code, "card_ref": dict(card_ref),
                                                 "retried_by": "library.refresh"}}

    def _delivered_card(self, job: Mapping[str, Any]) -> tuple[bytes, list | None, dict | None]:
        """The card's bytes the job delivered, and the rows of its chunks with their reference (None when the job
        delivered none), as bound to the job and checked against their hashes."""
        job_id = str(job["job_id"])
        bindings = {row["artifact_id"]: row for row in job.get("artifact_bindings", [])}
        products = self.places.products(job_id)

        def read(artifact_id: str) -> bytes:
            row = bindings[artifact_id]
            data = windows_io_path(products / str(product_relative(job_id, str(row["locator"])))).read_bytes()
            if hashlib.sha256(data).hexdigest().upper() != str(row["sha256"]).upper():
                raise ValueError("Core_ARTIFACT_HASH_MISMATCH")
            return data

        card = read("core-card")
        if "core-chunks" not in bindings:
            return card, None, None
        chunks = [json.loads(line) for line in read("core-chunks").decode("utf-8").splitlines() if line.strip()]
        return card, chunks, {"job_id": job_id, "artifact_id": "core-chunks",
                              "sha256": str(bindings["core-chunks"]["sha256"]).upper()}

    async def run_forever(
        self,
        stop_event: asyncio.Event,
        *,
        idle_seconds: float = 0.4,
        copy_saved_vectors: bool = False,
    ) -> None:
        self._stop_event = stop_event
        self._dispatch_state  # initialize before entering pool threads
        if hasattr(self, "task_control_store"):
            self._reconcile_rollback_lifecycle()
        # Only the optional migration needs the startup setting. Queued jobs keep their own snapshots.
        if copy_saved_vectors:
            await asyncio.to_thread(self.executor.keep_earlier_vectors, stop_event.is_set)
        pool = ThreadPoolExecutor(max_workers=CORE_WORKER_CAPACITY, thread_name_prefix='MemoCore')
        active = set()
        try:
            while not stop_event.is_set():
                for future in list(active):
                    if not future.done():
                        continue
                    active.remove(future)
                    try:
                        future.result()
                    except (ExecutionControlSignal, CoreWorkerInterrupted):
                        # Cooperative interruption leaves the durable prefix;
                        # unrelated queued work remains schedulable.
                        pass
                    except Exception as error:
                        _atomic_json(self.places.jobs / ('scheduler_failure_'+uuid.uuid4().hex+'.json'),
                                     {'error_type':type(error).__name__, 'updated_at':utc_now(),
                                      'reason_code':'Core_SCHEDULER_ITERATION_FAILED'})
                if len(active) < CORE_WORKER_CAPACITY:
                    active.add(pool.submit(self.run_pending_once))
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=idle_seconds)
                except TimeoutError:
                    pass
        finally:
            # Dedicated pipeline threads cannot starve UI/service RPC workers.
            # Keep stop visible after cancellation of this async shell.
            stop_event.set()
            pool.shutdown(wait=False, cancel_futures=True)



__all__ = ["CoreVerticalWorker", "CoreWorkerInterrupted"]
