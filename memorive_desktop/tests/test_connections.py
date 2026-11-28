"""Connected apps (memorive/research/workspace/connections.py): bringing papers in through a preview,
their outputs, writing a managed block into a note, exporting, and actions queued for the desktop.
Everything runs in a temporary folder with plain markdown papers.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from memorive.research.workspace.service import ResearchWorkspace
from tests.modules.document_processing.made_pdf import text_pdf

SOURCE = Path(__file__).resolve().parents[1] / "source"
PAPER = "# Growth of K12\n\n" + "\n".join(f"Line {n}: growth doubled at 37 C." for n in range(1, 30))


@pytest.fixture
def workspace(tmp_path):
    opened = ResearchWorkspace(tmp_path / "workspace", catalog=lambda: [])
    yield opened
    opened.close()


@pytest.fixture
def vault(tmp_path):
    folder = tmp_path / "vault"
    folder.mkdir()
    (folder / "k12.md").write_bytes(PAPER.encode("utf-8"))
    return folder


def bring_in(workspace, connection, *paths):
    preview = workspace.connections.preview(connection["id"], paths=list(paths))
    return preview, workspace.connections.commit(preview["id"], preview["preview_hash"])


def test_a_picked_file_is_previewed_then_brought_in(workspace, vault):
    connection = workspace.connections.save("default", "Notes", "obsidian", str(vault), writeback=True)
    preview, job = bring_in(workspace, connection, "k12.md")
    assert preview["counts"] == {"new": 1, "updated": 0, "unchanged": 0, "blocked": 0}
    assert job["status"] == "COMPLETE"
    [document] = workspace.store.list("connector_document", "default")
    assert document["state"] == "active" and len(document["artifact_ids"]) == 1  # it has no bibliography
    assert document["file_hash"] == hashlib.sha256(PAPER.encode("utf-8")).hexdigest()
    again = workspace.connections.preview(connection["id"], paths=["k12.md"])
    assert again["counts"]["unchanged"] == 1


def test_what_an_app_sends_is_checked(workspace, vault):
    connection = workspace.connections.save("default", "Library", "zotero", str(vault))
    with pytest.raises(ValueError, match="ZOTERO_KEY_INVALID"):
        workspace.connections.preview(connection["id"], items=[{"title": "K12", "item_key": "bad"}])
    with pytest.raises(ValueError, match="ANNOTATION_PAGE_INVALID"):
        workspace.connections.preview(connection["id"], items=[{"title": "K12", "annotations": [{"page": 0}]}])
    with pytest.raises(ValueError, match="CONNECTOR_ITEM_FIELDS_INVALID"):
        workspace.connections.preview(connection["id"], items=[{"title": "K12", "secret": 1}])
    preview = workspace.connections.preview(connection["id"], items=[{"title": "K12", "item_key": "ABCD1234",
                                                                     "annotations": [{"text": "note", "page": 2}]}])
    assert preview["items"][0]["warnings"] == ["METADATA_ONLY_ATTACH_PDF_TO_PROCESS"]


def test_a_file_changed_after_the_preview_is_not_brought_in(workspace, vault):
    connection = workspace.connections.save("default", "Notes", "folder", str(vault))
    preview = workspace.connections.preview(connection["id"], paths=["k12.md"])
    (vault / "k12.md").write_bytes(b"changed after the preview")
    job = workspace.connections.commit(preview["id"], preview["preview_hash"])
    assert job["status"] == "ERROR" and job["steps"][0]["status"] == "ERROR"
    assert workspace.store.list("connector_document", "default") == []
    # Nothing is written for it either, not even its bibliography note.
    assert not (workspace.store.root / "connector_sources").exists()


def test_a_paper_brought_in_before_is_not_reused_once_its_file_changed(workspace, vault):
    connection = workspace.connections.save("default", "Notes", "folder", str(vault))
    bring_in(workspace, connection, "k12.md")
    earlier = workspace.connections.preview(connection["id"], paths=["k12.md"])  # unchanged at this point
    (vault / "k12.md").write_bytes(b"changed after the preview")
    job = workspace.connections.commit(earlier["id"], earlier["preview_hash"])
    assert job["status"] == "ERROR" and job["steps"][0]["error"] == "PREVIEW_SOURCE_CHANGED"


def test_a_pdf_replaced_by_one_without_text_is_not_brought_in(workspace, tmp_path):
    folder = tmp_path / "pdfs"
    folder.mkdir()
    text_pdf(folder / "k12.pdf", "Growth of strain K12 doubled at 37 C.")
    connection = workspace.connections.save("default", "Papers", "folder", str(folder))
    preview = workspace.connections.preview(connection["id"], paths=["k12.pdf"])
    text_pdf(folder / "k12.pdf", [])  # same name, no text layer
    job = workspace.connections.commit(preview["id"], preview["preview_hash"])
    assert job["status"] == "ERROR" and job["steps"][0]["error"] == "PREVIEW_SOURCE_CHANGED"


def test_a_damaged_pdf_does_not_stop_the_papers_after_it(workspace, vault):
    (vault / "damaged.pdf").write_bytes(b"this is not a PDF")
    connection = workspace.connections.save("default", "Papers", "folder", str(vault))
    _preview, job = bring_in(workspace, connection, "damaged.pdf", "k12.md")
    assert job["status"] == "PARTIAL"
    assert sorted((step["status"], step["error"]) for step in job["steps"]) == [
        ("COMPLETE", None), ("ERROR", "SOURCE_PDF_UNREADABLE")]


def test_a_plugin_that_brings_in_a_pdf_reads_one_json_answer(workspace, tmp_path):
    """The Obsidian and Zotero plugins and the developer SDK start the agent entry and read everything it
    prints as one JSON value. Opening a PDF once printed a warning before it: the paper was in, and the
    plugin reported a failure."""
    folder = tmp_path / "pdfs"
    folder.mkdir()
    text_pdf(folder / "k12.pdf", "Growth of strain K12 doubled at 37 C.")
    connection = workspace.connections.save("default", "Papers", "folder", str(folder))
    preview = workspace.connections.preview(connection["id"], paths=["k12.pdf"])
    done = subprocess.run(
        [sys.executable, "-B", "-m", "memorive.research.workspace.agent_entry",
         "--workspace", str(workspace.store.root), "--connector-call", "connector.commit"],
        input=json.dumps({"connection_id": connection["id"], "preview_id": preview["id"],
                          "preview_hash": preview["preview_hash"]}),
        env=dict(os.environ, PYTHONPATH=str(SOURCE)), capture_output=True, encoding="utf-8", timeout=100)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["status"] == "COMPLETE"
    [brought_in] = workspace.store.list("connector_document", "default")
    assert brought_in["state"] == "active"


def test_outputs_and_a_changed_file(workspace, vault):
    connection = workspace.connections.save("default", "Notes", "folder", str(vault))
    bring_in(workspace, connection, "k12.md")
    [document] = workspace.store.list("connector_document", "default")
    outputs = workspace.connections.outputs(connection["id"], document["id"])
    assert outputs["items"][0]["id"] == "source-summary"
    export = workspace.connections.export(connection["id"], document["id"])
    assert export["sha256"] == hashlib.sha256(Path(export["path"]).read_bytes()).hexdigest()
    (vault / "k12.md").write_bytes(b"edited in the app")
    with pytest.raises(ValueError, match="DOCUMENT_SOURCE_CHANGED"):
        workspace.connections.outputs(connection["id"], document["id"])
    refreshed = workspace.connections.refresh(connection["id"])
    assert refreshed["changed"] == [document["id"]]
    assert workspace.store.get("connector_document", document["id"])["state"] == "active"  # it was read again
    assert workspace.connections.outputs(connection["id"], document["id"])["items"]


def test_a_managed_block_is_written_once_and_a_user_edit_is_kept(workspace, vault):
    connection = workspace.connections.save("default", "Notes", "obsidian", str(vault), writeback=True)
    bring_in(workspace, connection, "k12.md")
    [document] = workspace.store.list("connector_document", "default")
    plan = workspace.connections.writeback_prepare(connection["id"], document["id"], "note-1", existing_text="My note")
    assert plan["status"] == "PREPARED" and plan["text"].startswith("My note\n\n<!-- memo:" + document["id"] + ":start -->")
    synced = workspace.connections.writeback_ack(connection["id"], plan["id"], plan["text_hash"])
    assert synced["status"] == "SYNCED" and "text" not in synced
    edited = plan["text"].replace("# k12", "# my own words")
    conflict = workspace.connections.writeback_prepare(connection["id"], document["id"], "note-1", existing_text=edited)
    assert (conflict["status"], conflict["reason"]) == ("CONFLICT", "USER_EDITED_MANAGED_BLOCK")
    with pytest.raises(ValueError, match="WRITEBACK_RECEIPT_INVALID"):
        workspace.connections.writeback_ack(connection["id"], plan["id"], "0" * 64)


def test_actions_are_queued_once_and_dispatched_by_the_desktop(workspace, vault):
    connection = workspace.connections.save("default", "Notes", "folder", str(vault))
    bring_in(workspace, connection, "k12.md")
    [document] = workspace.store.list("connector_document", "default")
    action = workspace.connections.queue(connection["id"], "ask", source_id=document["id"], question="What doubled?",
                                         request_id="companion-0001")
    again = workspace.connections.queue(connection["id"], "ask", source_id=document["id"], question="What doubled?",
                                        request_id="companion-0001")
    assert again["id"] == action["id"] and action["status"] == "QUEUED"
    with pytest.raises(ValueError, match="IDEMPOTENCY_CONFLICT"):
        workspace.connections.queue(connection["id"], "ask", source_id=document["id"], question="Other?", request_id="companion-0001")
    with pytest.raises(ValueError, match="ATTACHMENT_REQUIRED"):
        workspace.connections.queue(connection["id"], "process")
    workspace.connections.pump()
    dispatched = workspace.store.get("connector_action", action["id"])
    assert dispatched["status"] == "DISPATCHED"
    for future in list(workspace.futures.values()):
        future.result(timeout=60)
    assert workspace.job_status(dispatched["result"]["job_id"])["status"] == "COMPLETE"


def test_the_companion_reaches_only_its_own_connection(workspace, vault, tmp_path):
    mine = workspace.connections.save("default", "Notes", "folder", str(vault))
    other_folder = tmp_path / "other"
    other_folder.mkdir()
    (other_folder / "x.md").write_bytes(b"other")
    other = workspace.connections.save("default", "Other", "folder", str(other_folder))
    preview = workspace.connections.preview(other["id"], paths=["x.md"])
    with pytest.raises(ValueError, match="PREVIEW_SCOPE_MISMATCH"):
        workspace.connections.companion("connector.commit", {"connection_id": mine["id"], "preview_id": preview["id"],
                                                             "preview_hash": preview["preview_hash"]})
    with pytest.raises(ValueError, match="CONNECTOR_METHOD_NOT_ALLOWED"):
        workspace.connections.companion("memo.state", {})


def test_a_lost_database_gets_back_what_reading_a_paper_from_an_app_needs(tmp_path, vault):
    def opened():
        return ResearchWorkspace(tmp_path / "data" / "workspace" / "research_workspace", catalog=lambda: [], recover=True)

    workspace = opened()
    connection = workspace.connections.save("default", "Notes", "folder", str(vault))
    bring_in(workspace, connection, "k12.md")
    [document] = workspace.store.list("connector_document", "default")
    with workspace.store.read() as db:
        excerpt = db.execute("SELECT id FROM chunks WHERE artifact_id=? ORDER BY line_start",
                             (document["artifact_ids"][0],)).fetchone()[0]
    before = workspace.index.read(excerpt, "default")["text"]
    workspace.close()
    for path in (tmp_path / "data" / "workspace" / "research_workspace").glob("*.sqlite3*"):
        path.unlink()
    workspace = opened()
    try:
        assert workspace.index.read(excerpt, "default")["text"] == before
        assert workspace.connections.preview(connection["id"], paths=["k12.md"])["counts"]["new"] == 0
        (vault / "k12.md").write_bytes(b"changed in the app")
        with pytest.raises(ValueError, match="EVIDENCE_STALE"):
            workspace.index.read(excerpt, "default")
    finally:
        workspace.close()
