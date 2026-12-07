"""Papers a connected app sent to be processed (research/workspace/desktop_connections.py): their status is followed and
their results are read, and nothing is written while nothing changes. The inbox and the library are stand-ins.
"""
from __future__ import annotations

import hashlib
import time

import pytest

from memorive.research.workspace import desktop_connections
from memorive.research.workspace.service import ResearchWorkspace


class Desk:
    def __init__(self, root, monkeypatch):
        monkeypatch.setattr(desktop_connections, "FOLLOW_SECONDS", .05)
        monkeypatch.setattr(desktop_connections, "FINISHED_SECONDS", .2)
        self.ws = ResearchWorkspace(root / "workspace", catalog=lambda: [])
        folder = root / "vault"
        folder.mkdir()
        (folder / "k12.md").write_text("# Growth of K12\n\nIt doubled at 37 C.\n", encoding="utf-8")
        self.connection = self.ws.connections.save("default", "Notes", "obsidian", str(folder), writeback=True)
        preview = self.ws.connections.preview(self.connection["id"], paths=["k12.md"])
        self.ws.connections.commit(preview["id"], preview["preview_hash"])
        [self.source] = [d["id"] for d in self.ws.store.list("connector_document", "default")]
        self.item, self.control, self.results, self.refreshed, self.asked = {"job_id": "job1", "state": "PROCESSING"}, "RUNNING", [], 0, 0
        monkeypatch.setattr(desktop_connections, "job_results", lambda library, job: list(self.results))

    def document(self):
        return self.ws.store.get("connector_document", self.source)

    def sent(self, **more):
        self.ws.store.put("connector_document", self.source, "default", dict(self.document(), processing={"item_id": "i1"}, **more))

    def start(self):
        desk = self

        class Service:
            def call(self, method, params):
                desk.asked += 1
                return {"control_state": desk.control}

        class Library:
            def refresh_core_products(self):
                desk.refreshed += 1

        desktop_connections.bind(self.ws, library=Library(), service=Service(), desktop_call=lambda method, params: dict(self.item),
                                 stage_inbox_paths=None)

    def until(self, true, seconds=10):
        end = time.monotonic() + seconds
        while not true():
            assert time.monotonic() < end, "it did not happen"
            time.sleep(.02)


@pytest.fixture
def desk(tmp_path, monkeypatch):
    made = Desk(tmp_path, monkeypatch)
    yield made
    made.ws.connector_stop.set()
    if made.ws.connector_thread:
        made.ws.connector_thread.join(10)
    made.ws.close()


def test_a_processed_paper_is_followed_and_its_results_are_kept(desk):
    desk.sent()
    desk.start()
    desk.until(lambda: desk.document()["processing"].get("control_state") == "RUNNING")
    desk.item, desk.control, desk.results = {"job_id": "job1", "state": "DONE"}, "SUCCEEDED", [
        {"id": "r1", "title": "Card", "kind": "CORE_CARD", "markdown": "# Card"}]
    desk.until(lambda: desk.document()["processing"].get("control_state") == "SUCCEEDED")
    assert desk.ws.connections.results_of(desk.document()) == desk.results and desk.refreshed == 1
    assert "result_items" not in desk.document()  # long, and the record is read and written often


def test_outputs_name_no_file_of_this_computer(desk, tmp_path):
    """memo.outputs gives an app or an Agent the paper's record and its results, without the path of the paper's file or
    of a result's file: an Agent reads the paper through the reading tools. Also results an earlier version kept in the
    record."""
    card = tmp_path / "card.md"
    card.write_bytes(b"# Card")
    result = {"id": "r1", "title": "Card", "kind": "CORE_CARD", "markdown": "# Card", "source_path": str(card),
              "source_hash": hashlib.sha256(b"# Card").hexdigest()}
    desk.sent(result_items=[result])
    outputs = desk.ws.connections.outputs(desk.connection["id"], desk.source)
    assert desk.document()["path"] and not {"path", "result_items"} & set(outputs["document"])
    assert outputs["items"][-1]["id"] == "r1" and not any("source_path" in item for item in outputs["items"])
    card.write_bytes(b"# Card, changed")  # the result's file is still checked
    with pytest.raises(ValueError, match="RESULT_SOURCE_CHANGED"):
        desk.ws.connections.outputs(desk.connection["id"], desk.source)


@pytest.mark.parametrize("name, text", [
    ("refs.bib", "@article{k12,title={Growth of K12},file={Full Text:C:/Users/someone/Zotero/storage/ABCD1234/paper.pdf:application/pdf}}\n"),
    ("refs.ris", "TY  - JOUR\nTI  - Growth of K12\nID  - k12\nL1  - C:/Users/someone/Zotero/storage/ABCD1234/paper.pdf\nER  - \n")],
    ids=["bib", "ris"])
def test_outputs_name_no_file_a_bibliography_names(desk, tmp_path, name, text):
    """A .bib or .ris from a reference manager names each entry's PDF where it lies on that computer (BibTeX file, RIS
    L1); the record keeps it as a suggestion, memo.outputs gives the entry without it."""
    folder = tmp_path / "references"
    folder.mkdir()
    (folder / name).write_text(text, encoding="utf-8")
    api = desk.ws.connections
    connection = api.save("default", "References", "bibliography", str(folder))
    preview = api.preview(connection["id"], bibliography=str(folder / name))
    api.commit(preview["id"], preview["preview_hash"])
    [document] = [d for d in desk.ws.store.list("connector_document", "default") if d["connection_id"] == connection["id"]]
    assert document["attachment_suggestions"] == ["C:/Users/someone/Zotero/storage/ABCD1234/paper.pdf"]
    shown = api.outputs(connection["id"], document["id"])["document"]
    assert shown["title"] == "Growth of K12" and not {"path", "attachment_suggestions"} & set(shown)


def test_what_an_earlier_version_gave_two_papers_in_common_is_parted_when_the_desktop_starts(desk):
    other = dict(desk.document(), source_key="other.md")
    desk.ws.store.put("connector_document", "src_other", "default", {k: v for k, v in other.items() if k not in {"id", "revision"}})
    assert desk.document()["artifact_ids"] == other["artifact_ids"]
    desk.start()
    desk.until(lambda: not set(desk.document()["artifact_ids"]) & set(desk.ws.store.get("connector_document", "src_other")["artifact_ids"]))
    desk.until(lambda: desk.document()["state"] == "active" and desk.document()["artifact_ids"])


def test_nothing_is_written_while_nothing_changes(desk):
    # A hundred processed papers wrote 10 MB a second, for as long as the app was open.
    desk.item, desk.control, desk.results = {"job_id": "job1", "state": "DONE"}, "SUCCEEDED", [
        {"id": "r1", "title": "Card", "kind": "CORE_CARD", "markdown": "x" * 4000}]
    desk.sent()
    desk.start()
    desk.until(lambda: desk.document()["processing"].get("control_state") == "SUCCEEDED" and desk.asked > 1)
    written, put = [], desk.ws.store.put
    desk.ws.store.put = lambda kind, *a, **k: (written.append(kind), put(kind, *a, **k))[1]
    asked = desk.asked
    desk.until(lambda: desk.asked > asked + 3)  # it is still looked at
    assert "connector_document" not in written and "connector_result" not in written


def test_results_kept_in_the_record_by_an_earlier_version_are_found(desk):
    old = [{"id": "r1", "title": "Card", "kind": "CORE_CARD", "markdown": "# Card"}]
    desk.sent(result_items=old)
    assert desk.ws.connections.results_of(desk.document()) == old
    assert [i["id"] for i in desk.ws.connections.outputs(desk.connection["id"], desk.source)["items"]][-1] == "r1"
    desk.item, desk.control, desk.results = {"job_id": "job1", "state": "DONE"}, "SUCCEEDED", old
    desk.start()
    desk.until(lambda: "result_items" not in desk.document())
    assert desk.ws.connections.results_of(desk.document()) == old and desk.refreshed == 0


def test_a_replaced_file_has_no_results(desk):
    desk.sent()
    desk.ws.store.put("connector_result", desk.source, "default", {"items": [{"id": "r1"}]})
    assert desk.ws.connections.results_of(desk.document()) == [{"id": "r1"}]
    (desk.ws.store.root.parent / "vault" / "k12.md").write_text("# Another text\n", encoding="utf-8")
    preview = desk.ws.connections.preview(desk.connection["id"], paths=["k12.md"])
    desk.ws.connections.commit(preview["id"], preview["preview_hash"])
    assert desk.ws.connections.results_of(desk.document()) == []
