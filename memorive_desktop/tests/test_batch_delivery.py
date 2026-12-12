"""Processing through the desktop connector and the real inbox, including restarts on either side
of the durable start. The library and settings use the batch fixture's examples. No model is called.
"""
from pathlib import Path
from types import SimpleNamespace

import pytest

from memorive.desktop.api.inbox_files import InboxFilesMixin
from memorive.desktop.current_task.workflow_mapping import build_core_execution_snapshot
from memorive.desktop.service.facade import ApplicationFacade
from memorive.documents.inbox import InboxController
from memorive.documents.inbox.service_adapter import InboxServiceAdapter
from memorive.documents.workflow.contracts import CoreExecutionResult
from memorive.documents.workflow.worker import CoreVerticalWorker
from memorive.platform.jobs.sandbox_store import SandboxJobStore
from memorive.research.workspace import desktop_connections
from memorive.research.workspace.service import ResearchWorkspace
from memorive.research.workspace.store import digest
from tests.test_batch_processing import batch
from test_workflow_embedding_split import _node


class Delivery:
    def __init__(self, root, papers):
        self.root, self.papers = root, papers
        self.stage = root / "stage"
        self.stage.mkdir()
        self.files = InboxFilesMixin()
        self.files._inbox_source_root = self.stage
        self.start()

    def start(self):
        ws = self.papers.ws
        self.inbox = InboxController(source_roots=[self.stage], data_root=self.root / "inbox",
                                     include_sample_projection=False)
        self.inbox.workflow_snapshot_provider = self.snapshot
        settings = SimpleNamespace(call=lambda *_: dict(settings=self.papers.settings, revision=self.papers.revision))
        library = SimpleNamespace(card_versions=SimpleNamespace(list_versions=lambda _: None),
                                  remember_bibliography=lambda *_: None)
        ws.connector_stop.set()  # take queued actions at the chosen time
        desktop_connections.bind(ws, library=library, service=settings, desktop_call=InboxServiceAdapter(self.inbox).call,
                                 stage_inbox_paths=self.copy)
        ws.connector_thread.join(3)

    def snapshot(self):
        return build_core_execution_snapshot(self.papers.settings, settings_revision=self.papers.revision)

    def copy(self, paths):
        return self.files.stage_inbox_paths(paths)

    def restart(self):
        root = self.papers.ws.store.root
        self.papers.ws.close()
        self.papers.ws = ResearchWorkspace(root)
        self.start()
        self.inbox.recover()

    def change_model(self):
        _node(self.papers.settings, "card_distill")["profile_ref"] = "elsewhere"
        self.papers.revision += 1

    def replace_source(self):
        (self.papers.folder / "new.md").write_text("# Revised\n\n" + "New results. " * 50, encoding="utf-8")
        connections = self.papers.ws.connections
        preview = connections.preview(self.papers.connection, paths=["new.md"])
        assert connections.commit(preview["id"], preview["preview_hash"])["status"] == "COMPLETE"

    def models(self):
        return [row["params"]["workflow_snapshot"]["workflow_config"]["nodes"]["03_CARD_DISTILL"]["profile_ref"]
                for row in self.inbox.store.list_intents()]


@pytest.fixture
def delivery(batch, tmp_path):
    return Delivery(tmp_path, batch)


@pytest.mark.parametrize("automatic", [True, False])
def test_a_refused_start_needs_a_new_preview_even_after_enabling_automatic_running(batch, delivery, automatic):
    delivery.inbox.set_auto_run(automatic)
    batch.commit(batch.preview("new"))
    delivery.change_model()
    batch.ws.connections.pump()
    delivery.inbox.set_auto_run(True)
    assert delivery.models() == []
    assert batch.actions()[0]["error"] == "BATCH_PLAN_CHANGED"
    batch.commit(batch.preview("new"))
    batch.ws.connections.pump()
    assert delivery.models() == ["elsewhere"]


@pytest.mark.parametrize("when", ["before_commit", "in_queue", "while_binding", "after_binding"])
def test_updated_sources_never_replace_the_chosen_version(batch, delivery, when, monkeypatch):
    preview = batch.preview("new", "also")
    original = batch.hash("new").upper()
    if when == "before_commit":
        delivery.replace_source()
    receipt = batch.commit(preview)
    if when == "before_commit":
        assert receipt["skipped"] == [{"source_id": batch.ids["new"], "status": "missing",
                                       "missing": [{"code": "ORIGINAL_CHANGED"}]}]
    if when == "in_queue":
        delivery.replace_source()
    bind = delivery.inbox.binder.bind

    def binding(source):
        if Path(source).name == "new.md" and when == "while_binding":
            Path(source).write_text("Different bytes in the staged copy.", encoding="utf-8")
        bound = bind(source)
        if Path(source).name == "new.md" and when == "after_binding":
            delivery.replace_source()
        return bound

    monkeypatch.setattr(delivery.inbox.binder, "bind", binding)
    batch.ws.connections.pump()
    delivery.inbox.set_auto_run(True)
    hashes = [row["params"]["content_sha256"] for row in delivery.inbox.store.list_intents()]
    expected = [batch.hash("also").upper()]
    if when == "after_binding":
        expected.append(original)
        assert batch.document("new")["file_hash"] == batch.hash("new")
        assert not batch.document("new").get("processing")
    assert sorted(hashes) == sorted(expected)
    if when != "after_binding":
        monkeypatch.setattr(delivery.inbox.binder, "bind", bind)
        batch.commit(batch.preview("new"))
        batch.ws.connections.pump()
        assert len(delivery.models()) == 2


@pytest.mark.parametrize("started, changed", [(False, False), (False, True), (True, True)])
def test_reopen_between_copy_and_connector_receipt(batch, delivery, monkeypatch, started, changed):
    class StopDesktop(Exception):
        pass

    store = delivery.inbox.store
    enqueue = store.enqueue_intent

    def stop(record):
        if started:
            enqueue(record)
        raise StopDesktop()

    monkeypatch.setattr(store, "enqueue_intent", stop)
    batch.commit(batch.preview("new"))
    with pytest.raises(StopDesktop):
        batch.ws.connections.pump()
    assert batch.actions()[0]["status"] == "RUNNING"
    assert delivery.models() == (["deepseek"] if started else [])
    delivery.restart()
    if changed:
        delivery.change_model()
    delivery.inbox.set_auto_run(True)
    batch.ws.connections.pump()
    delivery.inbox.set_auto_run(True)
    if changed and not started:
        assert delivery.models() == [] and batch.actions()[0]["error"] == "BATCH_PLAN_CHANGED"
        batch.commit(batch.preview("new"))
        batch.ws.connections.pump()
        assert delivery.models() == ["elsewhere"]
    else:
        assert delivery.models() == ["deepseek"]
        assert batch.actions()[0]["status"] == "DISPATCHED"


@pytest.mark.parametrize("already_started", [True, False])
def test_a_batch_follows_the_same_file_already_in_the_inbox(batch, delivery, already_started):
    delivery.inbox.set_auto_run(already_started)
    staged = delivery.copy([str(batch.folder / "new.md")])
    original = delivery.inbox.import_paths(staged["paths"], request_id="from-picker")["items"][0]["item"]
    batch.commit(batch.preview("new"))
    batch.ws.connections.pump()
    assert batch.actions()[0]["result"]["item_id"] == original["item_id"]
    assert delivery.models() == ["deepseek"]
    delivery.change_model()
    delivery.inbox.set_auto_run(True)
    assert delivery.models() == ["deepseek"]


def test_an_unversioned_preview_requires_a_new_choice_but_its_receipt_still_replays(batch, delivery):
    old = batch.preview("new")
    old["papers"][0].pop("file_hash", None)
    batch.ws.store.put("connector_batch", old["id"], "default", old)
    with pytest.raises(ValueError, match="BATCH_CONFLICT"):
        batch.commit(old)
    fresh = batch.preview("new")
    receipt = batch.commit(fresh)
    stored = batch.ws.store.get("connector_batch", fresh["id"])
    stored["papers"][0].pop("file_hash", None)
    batch.ws.store.put("connector_batch", fresh["id"], "default", stored)
    assert batch.commit(fresh) == receipt


@pytest.mark.parametrize("started", [False, True])
def test_old_queued_batches_can_only_recover_a_previous_start(batch, delivery, started):
    preview = batch.preview("new")
    document = batch.document("new")
    request = "batch_" + digest([preview["id"], document["id"]])[:32]
    batch.ws.connections.queue(batch.connection, "process", source_id=document["id"], request_id=request)
    if started:
        key = "stage_" + digest([document["document_id"], document["file_hash"]])[:28]
        staged = delivery.copy([document["path"]])
        batch.ws.store.put("connector_stage", key, "default", staged)
        item = delivery.inbox.import_paths(staged["paths"], request_id=key)["items"][0]["item"]
        delivery.inbox.dispatch(item["item_id"], idempotency_key=key)
    delivery.change_model()
    batch.ws.connections.pump()
    assert delivery.models() == (["deepseek"] if started else [])
    assert batch.actions()[0]["status"] == ("DISPATCHED" if started else "ERROR")


def test_a_single_paper_uses_the_same_start_as_automatic_import(batch, delivery, monkeypatch):
    delivery.inbox.set_auto_run(True)
    enqueue = delivery.inbox.store.enqueue_intent

    def switch_after_start(record):
        receipt = enqueue(record)
        delivery.change_model()
        return receipt

    monkeypatch.setattr(delivery.inbox.store, "enqueue_intent", switch_after_start)
    batch.ws.connections.queue(batch.connection, "process", source_id=batch.ids["new"])
    batch.ws.connections.pump()
    assert batch.actions()[0]["status"] == "DISPATCHED"
    assert delivery.models() == ["deepseek"]


def test_cancelling_a_pending_start_and_asking_again_uses_the_new_choice(batch, delivery):
    batch.commit(batch.preview("new"))
    batch.ws.connections.pump()
    [intent] = delivery.inbox.store.list_intents()
    delivery.inbox.cancel_dispatch(intent["item_id"], idempotency_key=intent["idempotency_key"])
    delivery.change_model()
    delivery.inbox.set_auto_run(True)
    [pending] = delivery.inbox.store.list_intents(state="PENDING")
    assert pending["params"]["workflow_snapshot"]["workflow_config"]["nodes"]["03_CARD_DISTILL"]["profile_ref"] == "elsewhere"


def test_only_the_approved_start_reaches_the_worker(batch, delivery, tmp_path, monkeypatch):
    delivery.inbox.set_auto_run(True)
    original = delivery.snapshot
    reads, executions = [], []

    def swap_after_read():
        reads.append(True)
        snapshot = original()
        delivery.change_model()
        return snapshot

    monkeypatch.setattr(delivery.inbox, "workflow_snapshot_provider", swap_after_read)
    batch.commit(batch.preview("new"))
    batch.ws.connections.pump()
    delivery.inbox.set_auto_run(True)

    def execute(context, *, completed_node_ids, on_node_completed):
        executions.append((context.workflow_config["nodes"]["03_CARD_DISTILL"]["profile_ref"], context.source_sha256))
        for done, node in enumerate(context.workflow_definition["nodes"], 1):
            on_node_completed(node["node_id"], done)
        return CoreExecutionResult(artifacts=())

    facade = ApplicationFacade(SandboxJobStore(tmp_path / "jobs", owner_id="paper"))
    worker = CoreVerticalWorker(facade=facade, inbox=delivery.inbox, profile_root=tmp_path / "profile",
                                workflow_snapshot_provider=delivery.snapshot, executor=SimpleNamespace(execute=execute))
    assert worker.run_pending_once()["status"] == "SUCCEEDED"
    assert worker.run_pending_once()["status"] == "IDLE"
    assert executions == [("deepseek", batch.hash("new").upper())]
    assert len(reads) == 1 and delivery.models() == ["deepseek"]
