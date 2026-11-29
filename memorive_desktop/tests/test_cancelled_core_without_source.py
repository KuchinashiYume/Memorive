"""An already cancelled document does not need to reacquire an unavailable original to finish its inbox intent."""
import pytest

from memorive.desktop.service.facade import ApplicationFacade
from memorive.documents.inbox import InboxController
from memorive.documents.storage import external
from memorive.documents.storage.files import remove_file
from memorive.documents.workflow.worker import CoreVerticalWorker, CoreWorkerInterrupted
from memorive.platform.jobs.durable_store import DurableJobStore
from memorive.platform.jobs.sandbox_store import SandboxJobStore
from tests.test_originals_held_elsewhere_processing import Desk


@pytest.mark.parametrize("externally_held", [False, True])
@pytest.mark.parametrize("backend", ["sqlite", "files"])
def test_cancellation_is_reconciled_offline_after_restart(tmp_path, monkeypatch, externally_held, backend):
    desk = Desk(tmp_path)
    def make_facade(owner):
        store = (DurableJobStore(tmp_path / "business.sqlite3", owner_id=owner) if backend == "sqlite"
                 else SandboxJobStore(tmp_path / "jobs", owner_id=owner))
        return ApplicationFacade(store)

    desk.facade = desk.worker.facade = make_facade("initial")
    item = desk.add(desk.zotero, desk.held() if externally_held else None)
    desk.inbox.set_auto_run(True)

    def crash_after_binding(_item):
        raise CoreWorkerInterrupted("synthetic stop after persistent binding")

    monkeypatch.setattr(desk.worker, "source_path", crash_after_binding)
    with pytest.raises(CoreWorkerInterrupted):
        desk.worker.run_pending_once()
    job_id = desk.inbox.store.read_item(item)["job_id"]
    current = desk.facade.get_job(job_id)
    desk.facade.cancel_job(job_id, expected_version=current["version"], idempotency_key="stop-queued")
    assert desk.facade.get_job(job_id)["control_state"] == "CANCELLED"
    remove_file(desk.copy_of(item))
    desk.zotero.unlink()
    lookups = []

    def unavailable(_held):
        lookups.append(_held)
        return external.MISSING, None

    monkeypatch.setattr(external, "where", unavailable)
    inbox = InboxController(source_roots=[tmp_path / "zotero", tmp_path / "mine"], data_root=tmp_path / "inbox",
                            include_sample_projection=False)
    facade = make_facade("restarted")
    worker = CoreVerticalWorker(facade=facade, inbox=inbox, profile_root=tmp_path / "profile",
                                workflow_snapshot_provider=desk.settings, executor=None)
    receipt = worker.run_pending_once()
    assert receipt["status"] == "CANCELLED"
    assert receipt["production_ingestion_performed"] is False
    assert [r["state"] for r in inbox.store.list_intents()] == ["CANCELLED"]
    current_item = inbox.store.read_item(item)
    assert (current_item["state"], current_item["terminal_state"]) == ("HANDED_OFF", "CANCELLED")
    assert facade.get_job(job_id)["control_state"] == "CANCELLED"
    assert worker.run_pending_once()["status"] == "IDLE"
    assert not lookups
