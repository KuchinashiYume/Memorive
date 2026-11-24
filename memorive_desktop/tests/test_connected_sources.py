"""What a connected app's papers become (research/workspace/connections.py): each is looked at on its own, and its text, its
bibliography, its annotations and the reader's notes are separate material with a link back. Plain files, no model.
"""
from __future__ import annotations

import sys

import pymupdf
import pytest

from memorive.research.workspace import connections as connections_module
from memorive.research.workspace.service import ResearchWorkspace


def pdf(path, *pages):
    path.parent.mkdir(parents=True, exist_ok=True)
    document = pymupdf.open()
    for text in pages:
        document.new_page().insert_text((72, 72), text)
    document.save(str(path))
    document.close()


ANNOTATIONS = [{"id": "ANNO0001", "text": "rise of 1.8 kPa per day", "comment": "I doubt this number.", "page": 2},
               {"id": "ANNO0002", "text": "hollow fibres", "comment": "", "page": 1},
               {"id": "ANNO0003", "text": "", "comment": "Ask the author about the controls.", "page": None}]


class Desk:
    def __init__(self, root):
        self.root = root
        self.ws = ResearchWorkspace(root / "workspace", catalog=lambda: [])
        self.connections = self.ws.connections
        self.vault, self.storage = root / "vault", root / "Zotero" / "storage"
        self.vault.mkdir()
        self.storage.mkdir(parents=True)
        self.notes = self.connections.save("default", "Notes", "obsidian", str(self.vault), writeback=True)
        self.library = self.connections.save("default", "Library", "zotero", str(self.storage.parent), writeback=True)

    def paper(self, **more):
        path = self.storage / "PDF00001" / "coated.pdf"
        if not path.exists():
            pdf(path, "Coated hollow fibres were used.", "They showed a pressure rise of 1.8 kPa per day.")
        return {"item_key": "ITEM0001", "attachment_key": "PDF00001", "library_id": "1", "title": "Coated fibres", "authors": ["Ada Example"],
                "year": "2024", "doi": "10.1/x", "abstract": "", "version": "3", "source_key": "ITEM0001:PDF00001", "path": str(path),
                "annotations": ANNOTATIONS, **more}

    def bring(self, connection, **what):
        preview = self.connections.preview(connection["id"], **what)
        return preview, self.connections.commit(preview["id"], preview["preview_hash"])

    def documents(self):
        return self.ws.store.list("connector_document", "default")

    def materials(self):
        """{material: the excerpts of it}"""
        made = {}
        for artifact in self.ws.store.list("artifact", "default"):
            if artifact["state"] == "active":
                with self.ws.store.read() as db:
                    ids = [r[0] for r in db.execute("SELECT id FROM chunks WHERE artifact_id=? ORDER BY line_start,page", (artifact["id"],))]
                made.setdefault(artifact["source_binding"]["material"], []).extend(self.ws.index.read(i, "default") for i in ids)
        return made

    def found(self, query):
        return [(r["title"], r.get("material")) for r in self.ws.index.search(query, "default", limit=8)["results"]]


@pytest.fixture
def desk(tmp_path):
    made = Desk(tmp_path)
    yield made
    made.ws.close()


# one paper does not stop the others

def test_what_cannot_be_brought_in_is_listed_with_the_reason(desk, monkeypatch):
    monkeypatch.setattr(connections_module, "MAX_FILE_BYTES", 4000)
    (desk.vault / "a.md").write_text("# A\n\nThe coating slowed fouling.\n", encoding="utf-8")
    (desk.vault / "scan.md").write_text("x" * 5000, encoding="utf-8")
    (desk.vault / "table.xlsx").write_bytes(b"x")
    (desk.root / "outside.md").write_text("x", encoding="utf-8")
    preview, job = desk.bring(desk.notes, paths=["a.md", "scan.md", "table.xlsx", "gone.md", str(desk.root / "outside.md")])
    assert preview["counts"] == {"new": 1, "updated": 0, "unchanged": 0, "blocked": 4}
    assert {r["title"]: r.get("problem") for r in preview["items"]} == {
        "a": None, "scan": "SOURCE_TOO_LARGE", "table": "CONNECTOR_FILE_FORMAT_UNSUPPORTED", "gone": "ATTACHMENT_MISSING",
        "outside": "SOURCE_OUTSIDE_VAULT"}
    assert job["status"] == "COMPLETE" and len(job["steps"]) == 1 and [d["title"] for d in desk.documents()] == ["a"]
    blocked = [r["source_id"] for r in preview["items"] if r["change"] == "blocked"]
    with pytest.raises(ValueError, match="PREVIEW_SELECTION_INVALID"):
        desk.connections.commit(preview["id"], preview["preview_hash"], blocked[:1])


def test_an_attachment_the_app_does_not_have_stops_only_itself(desk):
    preview, job = desk.bring(desk.library, items=[
        desk.paper(), {"title": "Supplement", "source_key": "ITEM0001:PDF00002", "problem": "ATTACHMENT_MISSING"}])
    assert [(r["title"], r.get("problem")) for r in preview["items"]] == [("Coated fibres", None), ("Supplement", "ATTACHMENT_MISSING")]
    assert job["status"] == "COMPLETE" and [d["title"] for d in desk.documents()] == ["Coated fibres"]


def test_what_is_too_long_is_shortened_and_said(desk):
    many = [{"id": f"A{n}", "text": "t", "comment": "", "page": 1} for n in range(2100)]
    preview = desk.connections.preview(desk.library["id"], items=[
        desk.paper(year="Published online 2019-03-01; in print 2019-04-11", annotations=many)])
    [row] = preview["items"]
    assert row["change"] == "new" and len(row["annotations"]) == 2000 and len(row["year"]) == 40
    assert set(row["warnings"]) == {"FIELD_SHORTENED", "ANNOTATIONS_SHORTENED"}


def test_the_same_file_twice_is_one_paper(desk):
    (desk.vault / "a.md").write_text("# A\n", encoding="utf-8")
    preview = desk.connections.preview(desk.notes["id"], paths=["a.md", str(desk.vault / "a.md")])
    assert len(preview["items"]) == 1


def test_a_preview_can_wait_for_the_window(desk):
    (desk.vault / "a.md").write_text("# A\n", encoding="utf-8")
    preview = desk.connections.preview(desk.notes["id"], paths=["a.md"], confirm_in_app=True)
    assert desk.ws.store.get("connector_preview", preview["id"])["waits"] is True
    desk.connections.commit(preview["id"], preview["preview_hash"])
    assert "waits" not in desk.ws.store.get("connector_preview", preview["id"])


# where the files may lie

@pytest.mark.skipif(sys.platform != "win32", reason="a folder link of Windows")
def test_a_folder_chosen_through_a_link_works_by_either_name(desk):
    import _winapi
    real, link = desk.root / "real", desk.root / "link"
    real.mkdir()
    (real / "a.md").write_text("# A\n\nThe coating slowed fouling.\n", encoding="utf-8")
    _winapi.CreateJunction(str(real), str(link))
    connection = desk.connections.save("default", "Linked", "obsidian", str(link))
    for path in (link / "a.md", real / "a.md", "a.md"):
        preview = desk.connections.preview(connection["id"], paths=[str(path)])
        assert [r["source_key"] for r in preview["items"]] == ["a.md"]
    desk.connections.commit(preview["id"], preview["preview_hash"])
    assert desk.found("coating fouling") == [("a", "note")]


def test_attachments_kept_in_another_folder_need_that_folder(desk):
    elsewhere = desk.root / "papers" / "linked.pdf"
    pdf(elsewhere, "A linked file about membranes.")
    item = desk.paper(path=str(elsewhere), source_key="ITEM0001:PDF00003", attachment_key="PDF00003", annotations=[])
    preview = desk.connections.preview(desk.library["id"], items=[item])
    assert preview["items"][0]["problem"] == "SOURCE_OUTSIDE_VAULT"
    desk.connections.save("default", "Library", "zotero", str(desk.storage.parent), desk.library["id"], desk.library["revision"], writeback=True,
                          attachment_roots=[str(elsewhere.parent)])
    desk.bring(desk.library, items=[item])
    assert ("Coated fibres", "paper") in desk.found("linked membranes")
    with pytest.raises(ValueError, match="CONNECTION_ROOT_INVALID"):  # an Obsidian vault is one folder
        desk.connections.save("default", "N", "obsidian", str(desk.vault), attachment_roots=[str(elsewhere.parent)])


# what a paper becomes

def test_text_bibliography_and_annotations_are_separate_and_lead_back(desk):
    desk.bring(desk.library, items=[desk.paper()])
    made = desk.materials()
    assert set(made) == {"paper", "bibliography", "annotation"}
    assert [(e["page"], e["source_uri"]) for e in made["paper"]] == [
        (1, "zotero://open-pdf/library/items/PDF00001?page=1"), (2, "zotero://open-pdf/library/items/PDF00001?page=2")]
    assert "10.1/x" in made["bibliography"][0]["text"] and "doubt" not in made["bibliography"][0]["text"]
    first, second, third = made["annotation"]
    assert (first["page"], first["annotation"]) == (2, {"key": "ANNO0001", "highlight": "rise of 1.8 kPa per day", "comment": "I doubt this number."})
    assert first["source_uri"] == "zotero://open-pdf/library/items/PDF00001?page=2&annotation=ANNO0001"
    assert "1.8 kPa" in first["text"] and "I doubt" in first["text"] and "hollow" not in first["text"]
    assert (second["page"], second["annotation"]["key"], second["annotation"]["comment"]) == (1, "ANNO0002", "")
    assert (third["page"], third["source_uri"]) == (None, "zotero://open-pdf/library/items/PDF00001?annotation=ANNO0003")
    assert desk.found("I doubt this number")[0] == ("Coated fibres · " + first["title"].split(" · ")[1], "annotation")


def test_a_reading_note_is_the_readers_own(desk):
    desk.bring(desk.library, items=[{"item_key": "ITEM0001", "note_key": "NOTE0001", "library_id": "1", "title": "Coated fibres: thoughts",
                                     "source_key": "ITEM0001:note:NOTE0001", "note": "The controls are missing.\n"}])
    [note] = desk.materials()["note"]
    assert note["source_uri"] == "zotero://select/library/items/NOTE0001" and "controls" in note["text"]


def test_a_paper_of_a_group_library_opens_there(desk):
    desk.bring(desk.library, items=[desk.paper(library_id="4", group_id="2456", source_key="2456:ITEM0001:PDF00001")])
    assert desk.materials()["paper"][0]["source_uri"] == "zotero://open-pdf/groups/2456/items/PDF00001?page=1"


def test_a_note_without_a_bibliography_makes_no_empty_one(desk):
    (desk.vault / "a.md").write_text("# A\n\nThe coating slowed fouling.\n", encoding="utf-8")
    desk.bring(desk.notes, paths=["a.md"])
    assert desk.found("DOI a coating fouling") == [("a", "note")]


def test_the_properties_of_a_note_are_its_bibliography(desk):
    (desk.vault / "a.md").write_text("---\nauthors: [Lin]\n---\nThe coating slowed fouling.\n", encoding="utf-8")
    desk.bring(desk.notes, items=[{"title": "Coated fibres", "path": "a.md", "authors": ["Lin"], "year": "2024", "doi": "", "tags": ["membrane"]}])
    [document] = desk.documents()
    assert (document["title"], document["source_key"], document["tags"]) == ("Coated fibres", "a.md", ["membrane"])
    assert "membrane" in desk.materials()["bibliography"][0]["text"]


def test_an_empty_bibliography_of_an_earlier_version_leaves_the_search(desk):
    (desk.vault / "a.md").write_text("# A\n\nThe coating slowed fouling.\n", encoding="utf-8")
    desk.bring(desk.notes, paths=["a.md"])
    [document] = desk.documents()
    note = desk.ws.store.root / "connector_sources" / document["id"] / "old.md"
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text("# a\n\nDOI: \n", encoding="utf-8")
    import hashlib
    desk.ws.index.add_library_file("default", path=note, root=desk.ws.store.root, external_id=document["id"] + ":metadata",
                                   expected_hash=hashlib.sha256(note.read_bytes()).hexdigest(), title="a · 书目与批注")
    desk.ws.store.put("connector_document", document["id"], "default", dict(document, fingerprint="as an earlier version made it"))
    assert len(desk.found("DOI coating")) == 2
    desk.bring(desk.notes, paths=["a.md"])
    assert desk.found("DOI coating") == [("a", "note")]


def test_the_model_is_told_whose_words_an_annotation_holds(tmp_path):
    from memorive.research.workspace import answering
    prompts = []

    def model(*, profile_ref, prompt, job_id, response_schema):
        prompts.append(prompt)
        words = "words" in response_schema.get("properties", {})
        return {"model_name": "m", "execution_receipt": {"status": "PASS", "token_usage": {"input_tokens": 1}},
                "response": {"words": ["doubt", "kPa"]} if words else {"answer": "x", "citations": [], "needs_agent": False}}

    desk = Desk(tmp_path)
    desk.ws.catalog = lambda: [{"profile_ref": "api:c", "eligible": True, "profile_kind": "API", "binding_hash": "c", "model_name": "m"}]
    desk.ws.model = model
    try:
        desk.bring(desk.library, items=[desk.paper()])
        thread = desk.ws.thread_create()
        desk.ws.attachments.configure(thread["id"], thread["revision"], {"profile_ref": "api:c", "include_project": True})
        desk.ws.ask(thread["id"], "Why do I doubt the 1.8 kPa?", "request-0001")
        for future in list(desk.ws.futures.values()):
            future.result(timeout=60)
        assert answering.READERS_OWN.strip() in prompts[-1] and '"material":"annotation"' in prompts[-1].replace(" ", "")
    finally:
        desk.ws.close()
