"""A failed task is deleted: its file in the inbox waits again, and is processed anew with the settings of that time.

The inbox, the job store, the document worker and the page's controller are the real ones; only the steps are not.
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from memorive.desktop.current_task import CurrentTaskProductController
from memorive.desktop.service.adapters import RealFacadeAdapter
from memorive.desktop.service.composite_adapter import CompositeServiceAdapter
from memorive.desktop.service.control_store import ControlStore
from memorive.desktop.service.facade import ApplicationFacade
from memorive.documents.inbox import InboxController
from memorive.documents.inbox.service_adapter import InboxServiceAdapter
from memorive.documents.workflow.contracts import Core_NODE_IDS, CoreExecutionResult
from memorive.documents.workflow.worker import CoreVerticalWorker
from memorive.platform.jobs.sandbox_store import SandboxJobStore

CONTRACTS = Path(__file__).resolve().parents[1] / "contracts" / "verification"


class Desk:
    """One paper in the inbox, and a worker whose third step cannot be made by the first model."""

    def __init__(self, root: Path):
        self.model = "first"
        self.facade = ApplicationFacade(SandboxJobStore(root / "jobs", owner_id="failed-task"))
        (root / "source").mkdir()
        (root / "source" / "paper.md").write_text("the paper", encoding="utf-8")
        self.inbox = InboxController(source_roots=[root / "source"], data_root=root / "inbox", include_sample_projection=False)
        self.inbox.workflow_snapshot_provider = self.settings
        self.worker = CoreVerticalWorker(facade=self.facade, inbox=self.inbox, profile_root=root / "profile",
                                         workflow_snapshot_provider=self.settings, executor=self)
        service = CompositeServiceAdapter(RealFacadeAdapter(self.facade), None, InboxServiceAdapter(self.inbox))
        self.tasks = CurrentTaskProductController(SimpleNamespace(call=service.call), ControlStore(root / "control"), CONTRACTS,
                                                  task_lifecycle_root=root / "tasks")
        self.item_id = self.inbox.import_paths([root / "source" / "paper.md"], request_id="import")["items"][0]["item"]["item_id"]

    def settings(self):
        return {"configuration_ready": True, "settings_sha256": "A" * 64, "workflow_config": {"model": self.model},
                "workflow_definition": {"nodes": [{"node_id": node} for node in Core_NODE_IDS]}}

    def execute(self, context, *, completed_node_ids, on_node_completed):
        for done, node in enumerate(Core_NODE_IDS, 1):
            if done == 3 and context.workflow_config["model"] == "first":
                raise ValueError("CORE_EVIDENCE_EXTRACTION_FAILED")
            on_node_completed(node, done)
        return CoreExecutionResult(artifacts=())

    @property
    def item(self):
        return self.inbox.store.read_item(self.item_id)

    def fail(self):
        self.inbox.set_auto_run(True)
        assert self.worker.run_pending_once()["status"] == "FAILED"
        assert (self.item["state"], self.item["error"]["code"]) == ("ERROR", "CORE_EVIDENCE_EXTRACTION_FAILED")
        return self.item["job_id"]


@pytest.fixture
def desk(tmp_path):
    return Desk(tmp_path)


@pytest.mark.parametrize("by_itself", [False, True])
def test_the_file_of_a_deleted_failed_task_is_processed_anew(desk, by_itself):
    failed = desk.fail()
    desk.inbox.set_auto_run(by_itself)
    desk.model = "second"
    assert desk.tasks.call("current_task.delete_failed", {"job_id": failed})["removed_from_task_projection"]
    [card] = desk.inbox.projection()["cards"]
    assert (card["state"], card["display_state"], card["error"], card["delete_visible"]) == ("QUEUED", "已排队", None, True)
    if not by_itself:
        assert desk.worker.run_pending_once()["status"] == "IDLE"
        assert desk.inbox.set_logic_review(desk.item_id, selected=True)["logic_review_selected"]  # the choices are open again
        assert desk.inbox.set_auto_run(True)["dispatched_item_ids"] == [desk.item_id]
    again = desk.worker.run_pending_once()
    assert (again["status"], desk.item["state"], desk.item["job_id"]) == ("SUCCEEDED", "HANDED_OFF", again["job_id"])
    job = desk.facade.get_job(again["job_id"])
    assert again["job_id"] != failed and job["snapshots"]["workflow_config"]["content"]["model"] == "second"
    assert desk.facade.get_job(failed)["control_state"] == "FAILED"  # its record stays


def test_it_may_fail_and_be_deleted_again(desk):
    first = desk.fail()
    desk.tasks.call("current_task.delete_failed", {"job_id": first})
    assert desk.worker.run_pending_once()["status"] == "FAILED"
    second = desk.item["job_id"]
    desk.model = "second"
    desk.tasks.call("current_task.delete_failed", {"job_id": second})
    assert desk.worker.run_pending_once()["status"] == "SUCCEEDED" and len({first, second, desk.item["job_id"]}) == 3


def test_a_file_that_is_processed_again_is_left_alone(desk):
    """The failed task was repeated before it was deleted."""
    failed = desk.fail()
    desk.inbox.dispatch_core_successor(desk.item_id, predecessor_job_id=failed, successor_job_id="job-next",
                                       resume_from_node_id=Core_NODE_IDS[2], idempotency_key="again")
    desk.tasks.call("current_task.delete_failed", {"job_id": failed})
    assert (desk.item["state"], desk.item["job_id"]) == ("PROCESSING", "job-next")


def test_a_paper_that_was_finished_before_is_not_processed_again(desk):
    """Only a repetition of some of its steps failed, and then a repetition of that one."""
    desk.model = "second"
    desk.inbox.set_auto_run(True)
    done = desk.worker.run_pending_once()["job_id"]
    last, failed = done, []
    for number in ("1", "2"):
        successor = desk.facade.retry_job(last, {"request_id": "request-" + number, "correlation_id": "correlation-" + number,
                                                 "resume_from_node_id": Core_NODE_IDS[2], "rollback_request_id": "rollback-" + number},
                                          "again-" + number)["job_id"]
        desk.inbox.dispatch_core_successor(desk.item_id, predecessor_job_id=last, successor_job_id=successor,
                                           resume_from_node_id=Core_NODE_IDS[2], idempotency_key="again-" + number)
        started = desk.facade.mark_running(successor, expected_version=desk.facade.get_job(successor)["version"])
        desk.facade.transition(successor, started["observed_version"], "FAILED", "Core_FAILED:CARD")
        desk.inbox.record_dispatch_receipt("again-" + number, succeeded=False, terminal=True, reason_code="CARD", job_id=successor,
                                           production_ingestion_performed=True, terminal_receipt=desk.facade.get_terminal_receipt(successor))
        last = successor
        failed.append(successor)
    desk.tasks.call("current_task.delete_failed", {"job_id": failed[0]})
    assert (desk.item["state"], desk.item["job_id"]) == ("ERROR", failed[1])  # the other one failed too, and is there
    desk.tasks.call("current_task.delete_failed", {"job_id": failed[1]})
    assert (desk.item["state"], desk.item["job_id"], desk.inbox.projection()["cards"]) == ("HANDED_OFF", done, [])
    assert desk.worker.run_pending_once()["status"] == "IDLE"


def test_a_file_that_is_gone_stays_an_error(desk):
    failed = desk.fail()
    desk.inbox.path_of(desk.item["bound_locator"]).unlink()
    desk.inbox.refresh()
    desk.tasks.call("current_task.delete_failed", {"job_id": failed})
    assert (desk.item["state"], desk.item["error"]["code"]) == ("ERROR", "INBOX_BOUND_FILE_MISSING_OR_CHANGED")


def test_a_file_that_was_removed_from_the_inbox_stays_removed(desk):
    failed = desk.fail()
    desk.inbox.soft_delete([desk.item_id], operation_id="removed")
    desk.tasks.call("current_task.delete_failed", {"job_id": failed})
    assert desk.item["state"] == "TRASHED" and desk.worker.run_pending_once()["status"] == "IDLE"
