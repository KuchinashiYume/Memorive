"""A paper whose job was marked succeeded, with the app stopping before the inbox receipt, is finished at the next
start from the job's record: no failure, no second run (documents/workflow/worker.py, _finish_succeeded)."""
from __future__ import annotations

import pytest

from memorive.desktop.service.facade import ApplicationFacade
from memorive.documents.inbox import InboxController
from memorive.documents.workflow.contracts import CoreExecutionResult
from memorive.documents.workflow.worker import CoreVerticalWorker, CoreWorkerInterrupted
from memorive.platform.jobs.sandbox_store import SandboxJobStore
from tests.test_originals_held_elsewhere_processing import Desk


class Paper(Desk):
    def execute(self, context, *, completed_node_ids, on_node_completed):
        super().execute(context, completed_node_ids=completed_node_ids, on_node_completed=on_node_completed)
        return CoreExecutionResult(artifacts=(), metrics={"pages": 9})


@pytest.mark.parametrize("record", ["written", "from_an_earlier_version"])
def test_a_stop_between_success_and_inbox_receipt_finishes_at_restart(tmp_path, monkeypatch, record):
    desk = Paper(tmp_path)
    item = desk.add(desk.zotero)
    desk.inbox.set_auto_run(True)

    def stop(*_args, **_kwargs):
        raise CoreWorkerInterrupted("the app stopped")

    monkeypatch.setattr(desk.inbox, "record_dispatch_receipt", stop)
    with pytest.raises(CoreWorkerInterrupted):
        desk.worker.run_pending_once()
    job_id = desk.inbox.store.read_item(item)["job_id"]
    assert desk.facade.get_job(job_id)["control_state"] == "SUCCEEDED"
    assert [row["state"] for row in desk.inbox.store.list_intents()] == ["PENDING"]
    if record == "from_an_earlier_version":
        (desk.worker.places.job(job_id) / "worker_result.json").unlink()

    class NotAgain:
        def execute(self, *args, **kwargs):
            raise AssertionError("a succeeded job does not run again")

    inbox = InboxController(source_roots=[tmp_path / "zotero", tmp_path / "mine"], data_root=tmp_path / "inbox",
                            include_sample_projection=False)
    worker = CoreVerticalWorker(facade=ApplicationFacade(SandboxJobStore(tmp_path / "jobs", owner_id="restarted")),
                                inbox=inbox, profile_root=tmp_path / "profile",
                                workflow_snapshot_provider=desk.settings, executor=NotAgain())
    receipt = worker.run_pending_once()

    assert receipt["status"] == "SUCCEEDED"
    assert receipt["metrics"] == ({"pages": 9} if record == "written" else {})
    assert [row["state"] for row in inbox.store.list_intents()] == ["TERMINAL_SUCCESS"]
    assert inbox.store.read_item(item)["state"] == "HANDED_OFF"
    assert worker.run_pending_once()["status"] == "IDLE"
