"""A paper's bibliography and short name in the library (documents/library/bibliography.py).

A paper keeps its id and its folders; the library shows and finds it by its short name, "Kim2021 Sleep and memory",
made from what Zotero sent, and the user may give it a name of their own that a restart and a later sync keep. The
names and titles below are made up.
"""
from __future__ import annotations

import json
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest

from memorive.desktop.service.control_store import ControlStore
from memorive.documents.library import LibraryProductController, LibraryProductError
from memorive.documents.library.bibliography import PaperBibliography
from memorive.research.workspace import desktop_connections
from memorive.research.workspace.connections import Connections
from memorive.research.workspace.service import ResearchWorkspace
from memorive.research.workspace.store import Store
from tests.test_library_listing import PAPER, Desk, sha

CONTRACTS = Path(__file__).resolve().parents[1] / "contracts" / "integration"
SOURCE = sha(PAPER)
ZOTERO = {"title": "Sleep and memory: a cohort study", "date": "2021-03-04", "doi": "10.1000/sleep.1",
          "creators": [{"creatorType": "editor", "lastName": "Lee", "firstName": "Bo"},
                       {"creatorType": "author", "lastName": "Kim", "firstName": "Ada"}],
          "library_id": "1", "item_key": "ABCD1234", "attachment_key": "EFGH5678"}


@pytest.fixture
def desk(tmp_path):
    return Desk(tmp_path)


def library(desk, tmp_path):
    """The library as the window has it; a new one reads the files again, as after a restart."""
    return LibraryProductController(SimpleNamespace(call=lambda *_: {}), ControlStore(tmp_path / "control"), CONTRACTS,
                                    tmp_path / "fixtures", tmp_path / "state", include_synthetic_projection=False,
                                    core_artifact_provider=desk.products.rows,
                                    bibliography=PaperBibliography(tmp_path / "data" / "library" / "bibliography.jsonl"))


def paper(shelf, search=""):
    [row] = shelf.call("library.list_artifacts", {"view": "literature", "search": search})["rows"]
    return row


def rename(shelf, name):
    return shelf.call("library.rename_paper", {"artifact_id": paper(shelf)["artifact_id"], "short_name": name})


def test_the_library_shows_and_finds_a_paper_by_its_short_name(desk, tmp_path):
    shelf = library(desk, tmp_path)
    assert (paper(shelf)["short_name"], paper(shelf)["short_name_edited"]) == ("Paper", False)  # from the file's name
    shelf.remember_bibliography(SOURCE.lower(), ZOTERO)
    row = paper(shelf)
    assert (row["short_name"], row["display_name"]) == ("Kim2021 Sleep and memory", "Paper")  # the first author's name
    assert row["bibliography"] == {"title": "Sleep and memory: a cohort study", "authors": ["Lee, Bo", "Kim, Ada"],
                                   "year": "2021", "doi": "10.1000/sleep.1",
                                   "zotero": {"library": "1", "item": "ABCD1234", "attachment": "EFGH5678"}}
    for term in ("kim2021", "cohort", "Ada", "10.1000/sleep.1"):
        assert paper(shelf, term)["artifact_id"] == row["artifact_id"]
    assert shelf.call("library.list_artifacts", {"view": "literature", "search": "Smith"})["rows"] == []


def test_the_users_short_name_stays_after_a_restart_and_a_sync(desk, tmp_path):
    shelf = library(desk, tmp_path)
    shelf.remember_bibliography(SOURCE, ZOTERO)
    folders = sorted(path.name for path in desk.folder.parent.iterdir())
    renamed = rename(shelf, "  睡眠  队列 ")
    assert renamed["status"] == "RENAMED"
    assert (renamed["artifact"]["short_name"], renamed["artifact"]["short_name_edited"]) == ("睡眠 队列", True)
    shelf = library(desk, tmp_path)  # after a restart
    assert paper(shelf)["short_name"] == "睡眠 队列"
    shelf.remember_bibliography(SOURCE, dict(ZOTERO, title="Sleep and memory in adults", date="2022"))  # changed in Zotero
    row = paper(shelf)
    assert (row["short_name"], row["bibliography"]["title"], row["bibliography"]["year"]) == \
        ("睡眠 队列", "Sleep and memory in adults", "2022")
    back = rename(shelf, "")["artifact"]
    assert (back["short_name"], back["short_name_edited"]) == ("Kim2022 Sleep and memory in adults", False)
    assert sorted(path.name for path in desk.folder.parent.iterdir()) == folders  # the folders keep their names
    assert paper(shelf)["artifact_id"] == row["artifact_id"]


def test_a_paper_without_a_bibliography_can_be_renamed(desk, tmp_path):
    shelf = library(desk, tmp_path)
    assert rename(shelf, "My paper")["artifact"]["short_name"] == "My paper"
    back = rename(shelf, "")["artifact"]
    assert (back["short_name"], back["short_name_edited"]) == ("Paper", False)


@pytest.mark.parametrize("name", ["a\x01b", "x" * 201, 12])
def test_a_short_name_the_library_cannot_show_is_refused(desk, tmp_path, name):
    shelf = library(desk, tmp_path)
    with pytest.raises(LibraryProductError, match="LIBRARY_SHORT_NAME_INVALID"):
        rename(shelf, name)
    with pytest.raises(LibraryProductError, match="LIBRARY_ARTIFACT_NOT_FOUND"):
        shelf.call("library.rename_paper", {"artifact_id": "core-product-unknown", "short_name": "x"})
    assert not (tmp_path / "data").exists()  # nothing was written


def test_a_sync_that_changes_nothing_writes_no_line(tmp_path):
    kept = PaperBibliography(tmp_path / "bibliography.jsonl")
    about = {"title": "Sleep", "creators": [{"creatorType": "author", "lastName": "Kim"}], "year": "2021"}
    kept.remember(SOURCE, **about)
    kept.remember(SOURCE.lower(), **about)
    [line] = (tmp_path / "bibliography.jsonl").read_text(encoding="utf-8").splitlines()
    record = json.loads(line)
    assert (record["id"], record["kind"], record["schema"], record["by"]) == \
        (SOURCE, "paper_bibliography", 1, {"as": "program", "who": "memo"})
    assert PaperBibliography(tmp_path / "bibliography.jsonl").of(SOURCE)["short_name"] == "Kim2021 Sleep"
    with pytest.raises(ValueError, match="LIBRARY_BIBLIOGRAPHY_SOURCE_INVALID"):
        kept.remember("not-a-hash", title="Sleep")


def test_zotero_creators_are_checked_and_a_processed_paper_follows_its_bibliography(tmp_path):
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "k12.md").write_text("# Growth of K12\n\nGrowth doubled at 37 C.\n", encoding="utf-8")
    workspace = ResearchWorkspace(tmp_path / "workspace", catalog=lambda: [])
    try:
        connection = workspace.connections.save("default", "Library", "zotero", str(vault))
        for creators in ([{"creatorType": "author", "lastName": 1}], [{"creatorType": "author", "email": "x"}],
                         ["Kim, Ada"], {"lastName": "Kim"}):
            with pytest.raises(ValueError, match="CONNECTOR_CREATORS_INVALID"):
                workspace.connections.preview(connection["id"], items=[{"title": "K12", "creators": creators}])
        item = {"title": "Growth of K12", "item_key": "ABCD1234", "path": str(vault / "k12.md"), "date": "2021",
                "creators": [{"creatorType": "author", "lastName": "Kim", "firstName": "Ada"}]}
        preview = workspace.connections.preview(connection["id"], items=[item])
        workspace.connections.commit(preview["id"], preview["preview_hash"])
        [document] = workspace.store.list("connector_document", "default")
        assert (document["creators"], document["date"]) == (item["creators"], "2021")
        seen = []

        def file_held_open(document):
            raise PermissionError("bibliography.jsonl is held open")
        workspace.connections.processing_bibliography = file_held_open
        workspace.store.put("connector_document", document["id"], "default", dict(document, processing={"item_id": "i1"}))
        changed = dict(item, creators=[{"creatorType": "author", "lastName": "Park", "firstName": "Ji"}])
        preview = workspace.connections.preview(connection["id"], items=[changed])
        job = workspace.connections.commit(preview["id"], preview["preview_hash"])
        assert job["status"] != "COMPLETE"  # the bibliography's file first: it could not be written, nothing changed
        assert workspace.store.get("connector_document", document["id"])["creators"] == item["creators"]
        workspace.connections.processing_bibliography = seen.append
        assert workspace.connections.retry(job["id"])["status"] == "COMPLETE"
        assert [d["creators"][0]["lastName"] for d in seen] == ["Park"]  # a paper not processed tells no one
        assert workspace.store.get("connector_document", document["id"])["creators"][0]["lastName"] == "Park"
    finally:
        workspace.close()


def test_a_paper_handed_over_for_processing_brings_its_bibliography(tmp_path):
    remembered = []
    stopped = Event()
    stopped.set()  # the background loop ends at once
    workspace = SimpleNamespace(store=Store(tmp_path / "workspace"), conversations=None, connector_stop=stopped)
    workspace.connections = Connections(workspace)
    desktop_connections.bind(
        workspace, library=SimpleNamespace(remember_bibliography=lambda *given: remembered.append(given)),
        service=SimpleNamespace(call=lambda *_: {}), stage_inbox_paths=lambda paths: {"paths": paths},
        desktop_call=lambda method, params: {"items": [{"item": {"item_id": "i1", "job_id": "j1", "state": "DEDUPLICATED",
                                                                  "duplicate_of": "i0"}}]} if method == "inbox.import_paths"
        else {"item_id": "i0", "job_id": "j0", "state": "DONE"})
    workspace.connector_thread.join(5)
    document = dict(ZOTERO, document_id="doc_1", connection_id="conn_1", project="default", path=str(tmp_path / "paper.pdf"),
                    file_hash=SOURCE.lower())
    assert workspace.connections.processing_submit(document, "request-1")["item_id"] == "i0"  # the PDF was there before
    assert remembered == [(SOURCE, document)]
