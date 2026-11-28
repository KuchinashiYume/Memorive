"""A paper's original that stays in Zotero (documents/storage/external.py, DATA_FILES.md).

memo keeps where the PDF is and its sha256. When the user renames or moves the attachment in Zotero, the next
sync gives its new path under the same keys: memo reads the original there, if it is still the same bytes.
"""
from __future__ import annotations

import hashlib

import pytest

from memorive.documents.storage import external
from memorive.research.workspace import desktop_connections
from memorive.research.workspace.service import ResearchWorkspace

PDF = b"%PDF-1.7\n% a synthetic paper\n1 0 obj << >> endobj\ntrailer << >>\n%%EOF\n"


@pytest.fixture
def ws(tmp_path):
    made = ResearchWorkspace(tmp_path / "data" / "workspace" / "research_workspace", recover=True)
    yield made
    made.close()


def _held(path, attachment="ABCD1234", library="1"):
    return external.checked({"held_by": "zotero", "path": str(path), "sha256": hashlib.sha256(PDF).hexdigest(),
                             "bytes": len(PDF), "item": "ITEM0001", "attachment": attachment, "library": library})


def _synced(ws, path, attachment="ABCD1234", library="1"):
    """What a Zotero sync leaves in the workspace for the attachment: its keys and where the file is now."""
    ws.store.put("connector_document", "doc_" + attachment + library, "default", {
        "connection_id": "conn_zotero", "title": "A synthetic paper", "attachment_key": attachment,
        "item_key": "ITEM0001", "library_id": library, "path": str(path)})


@pytest.fixture
def zotero(ws):
    desktop_connections.bind(ws, library=None, service=None, desktop_call=None, stage_inbox_paths=None)
    yield
    external._LOCATORS.pop("zotero", None)


def test_an_attachment_renamed_in_zotero_is_read_where_it_is_now(ws, zotero, tmp_path):
    first = tmp_path / "zotero" / "storage" / "ABCD1234" / "Smith - 2024.pdf"
    first.parent.mkdir(parents=True)
    first.write_bytes(PDF)
    held = _held(first)
    renamed = first.with_name("Smith et al. - 2024 - A synthetic paper.pdf")
    first.rename(renamed)
    _synced(ws, renamed)

    assert external.where(held) == (external.PRESENT, renamed)


def test_a_file_under_the_same_keys_with_other_bytes_is_a_changed_source(ws, zotero, tmp_path):
    first = tmp_path / "a.pdf"
    first.write_bytes(PDF)
    held = _held(first)
    first.unlink()
    replaced = tmp_path / "b.pdf"
    replaced.write_bytes(PDF + b"% annotated\n")
    _synced(ws, replaced)

    assert external.where(held) == (external.CHANGED, replaced)


def test_an_attachment_zotero_no_longer_has_is_missing(ws, zotero, tmp_path):
    first = tmp_path / "a.pdf"
    first.write_bytes(PDF)
    held = _held(first)
    first.unlink()
    other = tmp_path / "other.pdf"
    other.write_bytes(PDF)
    _synced(ws, other, library="2")  # the same key in another Zotero library is another attachment

    assert external.where(held) == (external.MISSING, first)


def test_processing_again_finds_the_renamed_attachment_without_the_window(ws, tmp_path):
    # The service process has no workspace: it reads what the window's last sync wrote, read only.
    first = tmp_path / "Smith - 2024.pdf"
    first.write_bytes(PDF)
    held = _held(first)
    renamed = tmp_path / "moved" / "Smith 2024.pdf"
    renamed.parent.mkdir()
    first.rename(renamed)
    _synced(ws, renamed)
    external.locate_with("zotero", lambda record: desktop_connections.zotero_path_in_file(ws.store.path, record))
    try:
        assert external.where(held) == (external.PRESENT, renamed)
    finally:
        external._LOCATORS.pop("zotero", None)


def test_a_version_zotero_synced_with_other_bytes_can_be_processed_as_a_paper_of_its_own(ws, tmp_path):
    first = tmp_path / "a.pdf"
    first.write_bytes(PDF)
    held = _held(first)
    ws.store.put("connector_document", "doc_ABCD12341", "default", {
        "connection_id": "conn_zotero", "source_id": "doc_ABCD12341", "state": "active", "attachment_key": "ABCD1234",
        "library_id": "1", "path": str(first), "file_hash": hashlib.sha256(PDF).hexdigest()})
    assert desktop_connections.zotero_version_to_process(ws, held) is None  # Zotero has the version memo processed

    first.write_bytes(PDF + b"% annotated\n")
    ws.store.put("connector_document", "doc_ABCD12341", "default", dict(
        ws.store.get("connector_document", "doc_ABCD12341"), file_hash=hashlib.sha256(PDF + b"% annotated\n").hexdigest()))

    assert desktop_connections.zotero_version_to_process(ws, held) == {"connection_id": "conn_zotero", "source_id": "doc_ABCD12341"}
