"""A PDF of Zotero is processed and memo keeps no copy of it (documents/storage/external.py, DATA_FILES.md).

The inbox and the document worker are the real ones; only the steps are not.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from memorive.desktop.service.facade import ApplicationFacade
from memorive.documents.inbox import InboxController
from memorive.documents.workflow.contracts import Core_NODE_IDS, CoreExecutionResult
from memorive.documents.workflow.worker import CoreVerticalWorker
from memorive.platform.jobs.sandbox_store import SandboxJobStore

PDF = b"%PDF-1.7\n% a synthetic paper\n1 0 obj << >> endobj\ntrailer << >>\n%%EOF\n"


class Desk:
    def __init__(self, root: Path):
        self.facade = ApplicationFacade(SandboxJobStore(root / "jobs", owner_id="held-elsewhere"))
        self.zotero = root / "zotero" / "storage" / "ABCD1234" / "Smith - 2024.pdf"
        self.zotero.parent.mkdir(parents=True)
        self.zotero.write_bytes(PDF)
        self.inbox = InboxController(source_roots=[root / "zotero", root / "mine"], data_root=root / "inbox",
                                     include_sample_projection=False)
        self.inbox.workflow_snapshot_provider = self.settings
        self.worker = CoreVerticalWorker(facade=self.facade, inbox=self.inbox, profile_root=root / "profile",
                                         workflow_snapshot_provider=self.settings, executor=self)
        self.before_success = None
        self.added = []

    def held(self):
        return {"held_by": "zotero", "path": str(self.zotero), "sha256": hashlib.sha256(PDF).hexdigest(),
                "bytes": len(PDF), "item": "ITEM0001", "attachment": "ABCD1234", "library": "1"}

    def add(self, path, held=None):
        batch = self.inbox.import_paths([path], request_id=f"import{len(self.added)}",
                                        **({"held_elsewhere": [held]} if held else {}))
        self.added.append(path)
        return batch["items"][0]["item"]["item_id"]

    def settings(self):
        return {"configuration_ready": True, "settings_sha256": "A" * 64, "workflow_config": {"model": "first"},
                "workflow_definition": {"nodes": [{"node_id": node} for node in Core_NODE_IDS]}}

    def execute(self, context, *, completed_node_ids, on_node_completed):
        for done, node in enumerate(Core_NODE_IDS, 1):
            on_node_completed(node, done)
        if self.before_success:
            self.before_success()
        return CoreExecutionResult(artifacts=())

    def copy_of(self, item_id):
        return self.inbox.path_of(str(self.inbox.store.read_item(item_id)["bound_locator"]))

    def run(self):
        self.inbox.set_auto_run(True)
        assert self.worker.run_pending_once()["status"] == "SUCCEEDED"


@pytest.fixture
def desk(tmp_path):
    return Desk(tmp_path)


def test_once_processed_memo_keeps_no_copy_and_zotero_keeps_its_file(desk):
    item = desk.add(desk.zotero, desk.held())
    copy = desk.copy_of(item)
    assert copy.read_bytes() == PDF  # while it is processed, memo reads its own fixed copy

    desk.run()

    assert not copy.exists()
    assert desk.zotero.read_bytes() == PDF


def test_a_file_changed_in_zotero_while_processing_keeps_the_copy_that_was_processed(desk):
    item = desk.add(desk.zotero, desk.held())
    copy = desk.copy_of(item)
    desk.before_success = lambda: desk.zotero.write_bytes(PDF + b"% annotated in Zotero\n")

    desk.run()

    assert copy.read_bytes() == PDF


def test_the_same_pdf_given_to_memo_itself_keeps_its_copy(desk, tmp_path):
    (tmp_path / "mine").mkdir()
    mine = tmp_path / "mine" / "paper.pdf"
    mine.write_bytes(PDF)
    desk.add(mine)
    held = desk.add(desk.zotero, desk.held())
    copy = desk.copy_of(held)

    desk.run()
    desk.inbox.set_auto_run(True)
    desk.worker.run_pending_once()

    assert copy.read_bytes() == PDF


def test_the_original_is_the_file_with_the_bytes_memo_processed(desk):
    # Zotero's record was read with one version; another reader saved into the file before memo bound it.
    desk.zotero.write_bytes(PDF + b"% annotated\n")
    item = desk.add(desk.zotero, desk.held())
    copy = desk.copy_of(item)
    desk.before_success = lambda: desk.zotero.write_bytes(PDF)  # and back to the version of the record

    desk.run()

    assert copy.read_bytes() == PDF + b"% annotated\n"  # the bytes processed stay: Zotero's file is not those now
