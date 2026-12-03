"""A file is not sent to processing while a step of the workflow has no model (documents/inbox/contracts.py,
WorkflowNotReady): it waits in the inbox, and starts once the models are set. Before, an intent was written with the
workflow that was not ready, the worker refused it, and the file showed "queued" for ever: a later dispatch with the
same key replayed the refused intent.

The inbox and the document worker are the real ones; only the steps are not.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from memorive.desktop.service.facade import ApplicationFacade
from memorive.desktop.service.service import _safe_error
from memorive.documents.inbox import InboxController
from memorive.documents.inbox.contracts import WorkflowNotReady, start_key
from memorive.documents.workflow.contracts import Core_NODE_IDS, CoreExecutionResult
from memorive.documents.workflow.worker import CoreVerticalWorker
from memorive.platform.jobs.sandbox_store import SandboxJobStore


class Desk:
    """Two papers in the inbox; the models of the workflow are set or not (ready)."""

    def __init__(self, root: Path):
        self.ready = False
        (root / "source").mkdir()
        self.papers = []
        for name in ("a.md", "b.md"):
            (root / "source" / name).write_text(f"the paper {name}", encoding="utf-8")
            self.papers.append(root / "source" / name)
        self.inbox = InboxController(source_roots=[root / "source"], data_root=root / "inbox", include_sample_projection=False)
        self.inbox.workflow_snapshot_provider = self.settings
        facade = ApplicationFacade(SandboxJobStore(root / "jobs", owner_id="waits-for-models"))
        self.worker = CoreVerticalWorker(facade=facade, inbox=self.inbox, profile_root=root / "profile",
                                         workflow_snapshot_provider=self.settings, executor=self)

    def settings(self):
        return {"configuration_ready": self.ready, "settings_sha256": "A" * 64, "workflow_config": {},
                "workflow_definition": {"nodes": [{"node_id": node} for node in Core_NODE_IDS]}}

    def execute(self, context, *, completed_node_ids, on_node_completed):
        for done, node in enumerate(Core_NODE_IDS, 1):
            on_node_completed(node, done)
        return CoreExecutionResult(artifacts=())

    def items(self):
        return [self.inbox.store.read_item(i["item_id"]) for i in self.inbox.store.list_items()]


@pytest.fixture
def desk(tmp_path):
    return Desk(tmp_path)


def test_a_file_sent_while_a_step_has_no_model_waits_and_starts_once_the_models_are_set(desk):
    [item] = [row["item"] for row in desk.inbox.import_paths(desk.papers[:1], request_id="import")["items"]]
    with pytest.raises(WorkflowNotReady):
        desk.inbox.dispatch(item["item_id"], idempotency_key=start_key(item["item_id"]))  # as a Zotero paper is sent
    assert desk.inbox.store.list_intents() == []
    assert desk.items()[0]["state"] == "QUEUED"
    assert desk.worker.run_pending_once()["status"] == "IDLE"

    desk.ready = True
    receipt = desk.inbox.dispatch(item["item_id"], idempotency_key=start_key(item["item_id"]))  # the same key again
    assert receipt["replayed"] is False and receipt["intent"]["state"] == "PENDING"
    desk.worker.run_pending_once()
    assert desk.items()[0]["job_id"]


def test_the_automatic_run_leaves_the_files_waiting_until_the_models_are_set(desk):
    desk.inbox.set_auto_run(True)
    imported = desk.inbox.import_paths(desk.papers, request_id="import")
    assert imported["auto_dispatch"] == [] and desk.inbox.store.list_intents() == []
    assert {item["state"] for item in desk.items()} == {"QUEUED"}
    assert desk.inbox.set_auto_run(True)["dispatched_item_ids"] == []  # turned on again: still not ready

    desk.ready = True
    assert sorted(desk.inbox.set_auto_run(True)["dispatched_item_ids"]) == sorted(item["item_id"] for item in desk.items())


def test_the_card_of_a_waiting_file_says_it_waits_for_the_models(desk):
    desk.inbox.set_auto_run(True)
    desk.inbox.import_paths(desk.papers, request_id="import")
    cards = desk.inbox.projection()["cards"]
    assert [card["waiting_for_models"] for card in cards] == [True, True]
    assert {card["state"] for card in cards} == {"QUEUED"}

    desk.ready = True
    desk.inbox.set_auto_run(True)
    assert not any(card["waiting_for_models"] for card in desk.inbox.projection()["cards"])


def test_a_file_already_dispatched_does_not_say_it_waits(desk):
    # Dispatched while the models were set, it stays queued until the worker takes it, and runs with the workflow
    # its intent froze, also if the settings change meanwhile.
    items = [row["item"] for row in desk.inbox.import_paths(desk.papers, request_id="import")["items"]]
    desk.ready = True
    desk.inbox.dispatch(items[0]["item_id"], idempotency_key=start_key(items[0]["item_id"]))
    desk.ready = False
    cards = {card["item_id"]: card for card in desk.inbox.projection()["cards"]}
    assert cards[items[0]["item_id"]]["state"] == "QUEUED" and not cards[items[0]["item_id"]]["waiting_for_models"]
    assert cards[items[1]["item_id"]]["waiting_for_models"]


def test_the_list_still_opens_when_the_workflow_cannot_be_read(desk):
    desk.inbox.import_paths(desk.papers, request_id="import")

    def broken():
        raise RuntimeError("Core_SETTINGS_STATE_UNAVAILABLE")

    desk.inbox.workflow_snapshot_provider = broken
    cards = desk.inbox.projection()["cards"]
    assert [card["state"] for card in cards] == ["QUEUED", "QUEUED"]
    assert not any(card["waiting_for_models"] for card in cards)


def test_its_code_reaches_the_window_and_the_companions():
    assert _safe_error(WorkflowNotReady())[:3] == ("INBOX_WORKFLOW_NOT_READY", "validation", True)
    strings = (Path(__file__).resolve().parents[1] / "integrations/shared/strings.js").read_text(encoding="utf-8")
    assert "'error.INBOX_WORKFLOW_NOT_READY'" in strings


def test_waiting_for_chat_and_waiting_for_an_enabled_embedding_are_distinguishable(desk):
    desk.inbox.import_paths(desk.papers, request_id="import")
    for status in ("OFF", "UNAVAILABLE"):
        desk.inbox.workflow_snapshot_provider = lambda: dict(desk.settings(), embedding_status=status)
        cards = desk.inbox.projection()["cards"]
        assert all(card["waiting_for_models"] and card["embedding_status"] == status for card in cards)
    desk.ready = True
    assert all(card["embedding_status"] is None for card in desk.inbox.projection()["cards"])


def test_scheduler_only_opens_earlier_vectors_when_requested(desk):
    import asyncio

    copied = []
    desk.keep_earlier_vectors = lambda stopped: copied.append(stopped())
    desk.worker.workflow_snapshot_provider = lambda: pytest.fail("startup should not resolve a new job")

    async def start(copy):
        stop = asyncio.Event()
        stop.set()
        await desk.worker.run_forever(stop, copy_saved_vectors=copy)

    asyncio.run(start(False))
    assert not copied
    asyncio.run(start(True))
    assert copied == [True]
