"""A connected app's papers change (research/workspace/connections.py): an edited note, a new annotation, a renamed file. What
was brought in is read again; what stayed the same keeps its excerpts, so the answers that cite it still open it.
"""
from __future__ import annotations

import shutil
import sys

import pytest

from tests.test_connected_sources import ANNOTATIONS, Desk


@pytest.fixture
def desk(tmp_path):
    made = Desk(tmp_path)
    (made.vault / "a.md").write_text("# A\n\nThe coating slowed fouling.\n", encoding="utf-8")
    yield made
    made.ws.close()


def excerpts(desk, material):
    return {e["id"]: e for e in desk.materials().get(material, [])}


def test_an_edited_note_is_found_by_its_new_words(desk):
    # It left the search until it was previewed and brought in again by hand.
    desk.bring(desk.notes, paths=["a.md"])
    (desk.vault / "a.md").write_text("# A\n\nThe coating slowed fouling.\n\nPolydopamine held.\n", encoding="utf-8")
    [done] = desk.connections.update(desk.notes["id"], paths=["a.md"])["items"]
    assert done["change"] == "updated" and desk.found("polydopamine coating") == [("a", "note")]
    [again] = desk.connections.update(desk.notes["id"], paths=["a.md"])["items"]
    assert again["change"] == "unchanged"


def test_what_was_not_brought_in_is_left_alone(desk):
    (desk.vault / "diary.md").write_text("# Diary\n", encoding="utf-8")
    [done] = desk.connections.update(desk.notes["id"], paths=["diary.md"])["items"]
    assert done["change"] == "unknown" and desk.documents() == []


def test_a_new_annotation_leaves_the_paper_and_its_bibliography_as_they_are(desk):
    # One highlight took the whole paper out of the search.
    desk.bring(desk.library, items=[desk.paper()])
    paper, bibliography, before = excerpts(desk, "paper"), excerpts(desk, "bibliography"), excerpts(desk, "annotation")
    more = ANNOTATIONS + [{"id": "ANNO0004", "text": "lower", "comment": "Compare with Lin.", "page": 2}]
    [done] = desk.connections.update(desk.library["id"], items=[desk.paper(annotations=more)])["items"]
    assert done["change"] == "updated"
    assert excerpts(desk, "paper").keys() == paper.keys() and excerpts(desk, "bibliography").keys() == bibliography.keys()
    now = excerpts(desk, "annotation")
    assert len(now) == 4 and not now.keys() & before.keys() and any("Compare with Lin" in e["text"] for e in now.values())


def test_the_last_annotation_goes_and_nothing_of_it_is_found(desk):
    desk.bring(desk.library, items=[desk.paper()])
    desk.connections.update(desk.library["id"], items=[desk.paper(annotations=[])])
    assert "annotation" not in desk.materials() and len(excerpts(desk, "paper")) == 2


def test_a_renamed_note_is_the_same_note(desk):
    desk.bring(desk.notes, paths=["a.md"])
    [document] = desk.documents()
    before = excerpts(desk, "note")
    (desk.vault / "sub").mkdir()
    (desk.vault / "a.md").rename(desk.vault / "sub" / "b.md")
    [done] = desk.connections.moved(desk.notes["id"], [{"from": "a.md", "to": "sub/b.md"}])["items"]
    [now] = desk.documents()
    assert done["change"] == "updated" and (now["id"], now["artifact_ids"]) == (document["id"], document["artifact_ids"])
    after = excerpts(desk, "note")
    assert after.keys() == before.keys()
    [e] = after.values()
    assert (e["title"], e["source_uri"]) == ("b", "obsidian://open?vault=vault&file=sub%2Fb.md")
    preview = desk.connections.preview(desk.notes["id"], paths=["sub/b.md"])
    assert preview["counts"]["unchanged"] == 1 and preview["items"][0]["source_id"] == document["id"]


def test_a_note_renamed_and_edited_is_followed_too(desk):
    desk.bring(desk.notes, paths=["a.md"])
    (desk.vault / "a.md").rename(desk.vault / "b.md")
    (desk.vault / "b.md").write_text("# B\n\nPolydopamine held.\n", encoding="utf-8")
    desk.connections.moved(desk.notes["id"], [{"from": "a.md", "to": "b.md"}])
    assert desk.found("polydopamine") == [("b", "note")] and len(desk.documents()) == 1


def search(desk, query, *keys):
    ids = {d["source_key"]: d["id"] for d in desk.documents() if d["state"] == "active"}
    found = desk.connections.search(desk.notes["id"], query, source_ids=[ids[k] for k in keys] or None)["results"]
    return {(r["title"], "graphene" in r["text"].lower(), "zeolite" in r["text"].lower()) for r in found}


def write(desk, name, text):
    (desk.vault / name).write_text(text, encoding="utf-8")


TEMPLATE = "# Reading note\n\nQuestion and method:\n"


def test_two_notes_made_from_one_template_are_two(desk):
    # They had one material: what was written into the one was cited for the other.
    write(desk, "one.md", TEMPLATE)
    write(desk, "two.md", TEMPLATE)
    desk.bring(desk.notes, paths=["one.md", "two.md"])
    write(desk, "one.md", TEMPLATE + "Zeolite adsorbed ammonia.\n")
    desk.connections.update(desk.notes["id"], paths=["one.md"])
    assert search(desk, "zeolite method", "two.md") == {("two", False, False)}
    write(desk, "two.md", TEMPLATE + "Graphene conducted heat.\n")
    desk.connections.update(desk.notes["id"], paths=["two.md"])
    assert search(desk, "graphene zeolite method", "one.md") == {("one", False, True)}
    assert search(desk, "graphene zeolite method") == {("one", False, True), ("two", True, False)}
    one, two = (d for d in desk.documents() if d["source_key"] in {"one.md", "two.md"})
    assert one["document_id"] != two["document_id"]
    desk.connections.remove(desk.notes["id"], [d["id"] for d in (one, two) if d["source_key"] == "one.md"])
    assert search(desk, "graphene zeolite method") == {("two", True, False)}


def test_the_same_pdf_at_two_items_leads_to_each_and_one_can_go(desk):
    one = desk.paper(annotations=[])
    path = desk.storage / "PDF00002" / "coated.pdf"
    path.parent.mkdir()
    shutil.copy(one["path"], path)
    two = desk.paper(item_key="ITEM0002", attachment_key="PDF00002", source_key="ITEM0002:PDF00002", path=str(path), title="The duplicate", annotations=[])
    desk.bring(desk.library, items=[one, two])
    links = {r["source_uri"].split("?")[0][-8:] for r in desk.connections.search(desk.library["id"], "pressure rise kPa per day")["results"] if r["material"] == "paper"}
    assert links == {"PDF00001", "PDF00002"} and len({d["document_id"] for d in desk.documents()}) == 1  # one paper all the same
    desk.connections.update(desk.library["id"], items=[{"title": "The duplicate", "source_key": "ITEM0002:PDF00002", "problem": "ATTACHMENT_MISSING"}])
    assert ("Coated fibres", "paper") in desk.found("pressure rise kPa per day")


def test_what_an_earlier_version_gave_two_notes_in_common_is_parted(desk):
    for name in ("one.md", "two.md", "gone.md"):
        write(desk, name, TEMPLATE)
    desk.bring(desk.notes, paths=["a.md", "one.md", "two.md", "gone.md"])
    documents = {d["source_key"]: d for d in desk.documents()}
    shared = documents["one.md"]["artifact_ids"]
    before = documents["a.md"]["artifact_ids"]
    for key, changed in [("two.md", {}), ("gone.md", {"state": "removed"})]:
        desk.ws.store.put("connector_document", documents[key]["id"], "default",
                          dict(documents[key], artifact_ids=shared, document_id=documents["one.md"]["document_id"], **changed))
    write(desk, "one.md", TEMPLATE + "Zeolite adsorbed ammonia.\n")
    write(desk, "two.md", TEMPLATE + "Graphene conducted heat.\n")
    desk.connections.part_shared()
    assert search(desk, "graphene zeolite method") == {("one", False, True), ("two", True, False)}
    documents = {d["source_key"]: d for d in desk.documents()}
    assert len({d["document_id"] for d in documents.values()}) == 4 and documents["gone.md"]["state"] == "removed"
    assert documents["a.md"]["artifact_ids"] == before and desk.found("coating fouling") == [("a", "note")]
    made = {k: d["revision"] for k, d in documents.items()}
    desk.connections.part_shared()  # the next start finds nothing to part
    assert {d["source_key"]: d["revision"] for d in desk.documents()} == made


def test_a_file_of_an_earlier_version_keeps_the_ids_of_its_excerpts(desk, monkeypatch):
    from memorive.research.workspace.evidence import EvidenceIndex
    real = EvidenceIndex.add_library_file

    def former(self, project, *, external_id, **more):
        if external_id.endswith(":file"):
            external_id = "doc_former:" + desk.notes["id"]
        return real(self, project, external_id=external_id, **more)

    with monkeypatch.context() as patched:
        patched.setattr(EvidenceIndex, "add_library_file", former)
        desk.bring(desk.notes, paths=["a.md"])
    [document] = desk.documents()
    desk.ws.store.put("connector_document", document["id"], "default", dict(document, document_id="doc_former"))
    write(desk, "a.md", "# A\n\nThe coating slowed fouling. Polydopamine held.\n")
    desk.connections.update(desk.notes["id"], paths=["a.md"])
    assert [d["artifact_ids"] for d in desk.documents()] == [document["artifact_ids"]] and desk.found("polydopamine coating") == [("a", "note")]


def test_a_note_can_take_the_name_of_one_that_was_taken_out_or_deleted(desk):
    for go in ("remove", "delete", "replace"):
        write(desk, "draft.md", "# Draft\n\nZeolite adsorbed ammonia.\n")
        write(desk, "final.md", "# Final\n\nOld words.\n")
        desk.bring(desk.notes, paths=["draft.md", "final.md"])
        if go == "remove":
            desk.connections.remove(desk.notes["id"], [d["id"] for d in desk.documents() if d["source_key"] == "final.md"])
        (desk.vault / "final.md").unlink()
        if go == "delete":
            desk.connections.refresh(desk.notes["id"])
        (desk.vault / "draft.md").rename(desk.vault / "final.md")
        [moved] = desk.connections.moved(desk.notes["id"], [{"from": "draft.md", "to": "final.md"}])["items"]
        assert moved["change"] in {"updated", "unchanged"}
        write(desk, "final.md", "# Draft\n\nZeolite adsorbed ammonia and methane.\n")
        [done] = desk.connections.update(desk.notes["id"], paths=["final.md"])["items"]
        assert done["change"] == "updated" and search(desk, "zeolite methane") == {("final", False, True)}
        assert [d["state"] for d in desk.documents() if d["source_key"] == "final.md"].count("active") == 1
        desk.connections.refresh(desk.notes["id"])
        assert search(desk, "zeolite methane") == {("final", False, True)} and not search(desk, "old words")
        desk.connections.remove(desk.notes["id"], [d["id"] for d in desk.documents() if d["state"] != "removed"])


def test_a_new_note_can_have_the_name_another_had_before(desk):
    write(desk, "draft.md", "# Draft\n\nZeolite adsorbed ammonia.\n")
    desk.bring(desk.notes, paths=["draft.md"])
    for n in (1, 2):
        (desk.vault / "draft.md").rename(desk.vault / f"final {n}.md")
        desk.connections.moved(desk.notes["id"], [{"from": "draft.md", "to": f"final {n}.md"}])
        write(desk, "draft.md", f"# Draft {n}\n\nGraphene conducted heat.\n")
        desk.bring(desk.notes, paths=["draft.md"])
    assert sorted(d["source_key"] for d in desk.documents() if d["state"] == "active") == ["draft.md", "final 1.md", "final 2.md"]
    assert search(desk, "zeolite ammonia") == {("final 1", False, True)}


@pytest.mark.skipif(sys.platform != "win32", reason="a folder link of Windows")
def test_a_vault_opened_through_a_link_is_followed_and_stays_when_its_connection_is_edited(desk):
    import _winapi
    link = desk.root / "link"
    _winapi.CreateJunction(str(desk.vault), str(link))
    connection = desk.connections.save("default", "Linked", "obsidian", str(link))
    item = {"title": "a", "path": str(link / "a.md")}  # as the plugin names it
    desk.bring(connection, items=[item])
    write(desk, "a.md", "# A\n\nZeolite adsorbed ammonia.\n")
    [done] = desk.connections.update(connection["id"], items=[item])["items"]
    assert done["change"] == "updated" and desk.found("zeolite ammonia") == [("a", "note")]
    connection = desk.connections.save("default", "Another name", "obsidian", connection["root"], connection["id"], connection["revision"])
    write(desk, "a.md", "# A\n\nGraphene conducted heat.\n")
    [done] = desk.connections.update(connection["id"], items=[item])["items"]
    assert done["change"] == "updated" and desk.found("graphene heat") == [("a", "note")]
    write(desk, "b.md", "# B\n\nMembranes.\n")
    preview = desk.connections.preview(connection["id"], items=[{"title": "b", "path": str(link / "b.md")}])
    assert preview["counts"]["new"] == 1
    link.rmdir()  # the link alone is gone: the folder is where it was
    assert desk.connections.preview(connection["id"], paths=["b.md"])["counts"]["new"] == 1


def test_a_title_the_user_gave_stays_when_the_file_is_renamed(desk):
    desk.bring(desk.notes, items=[{"title": "Coated fibres", "path": "a.md", "authors": ["Lin"]}])
    (desk.vault / "a.md").rename(desk.vault / "b.md")
    desk.connections.moved(desk.notes["id"], [{"from": "a.md", "to": "b.md"}])
    [now] = desk.documents()
    assert (now["title"], now["authors"], now["source_key"]) == ("Coated fibres", ["Lin"], "b.md")
    (desk.vault / "b.md").write_text("# B\n\nPolydopamine held.\n", encoding="utf-8")
    desk.connections.update(desk.notes["id"], paths=["b.md"])
    assert desk.documents()[0]["title"] == "Coated fibres"


def test_changes_made_while_the_app_was_closed_are_read_later(desk):
    (desk.vault / "gone.md").write_text("# Gone\n\nAn old remark.\n", encoding="utf-8")
    desk.bring(desk.notes, paths=["a.md", "gone.md"])
    (desk.vault / "a.md").write_text("# A\n\nPolydopamine held.\n", encoding="utf-8")
    (desk.vault / "gone.md").unlink()
    done = desk.connections.refresh(desk.notes["id"])
    assert len(done["changed"]) == len(done["missing"]) == 1
    assert desk.found("polydopamine") == [("a", "note")] and desk.found("old remark") == []
    (desk.vault / "gone.md").write_text("# Gone\n\nAn old remark.\n", encoding="utf-8")  # it comes back
    assert len(desk.connections.refresh(desk.notes["id"])["changed"]) == 1 and desk.found("old remark") == [("gone", "note")]


def test_a_file_that_cannot_be_read_any_more_is_not_cited(desk):
    desk.bring(desk.library, items=[desk.paper()])
    (desk.storage / "PDF00001" / "coated.pdf").write_bytes(b"%PDF-1.4 damaged")
    [done] = desk.connections.update(desk.library["id"], items=[desk.paper()])["items"]
    assert (done["change"], done["problem"]) == ("blocked", "SOURCE_PDF_UNREADABLE") and desk.found("pressure rise kPa") == []
    assert desk.documents()[0]["state"] == "changed"


def test_a_paper_is_taken_out_and_can_come_back(desk):
    desk.bring(desk.notes, paths=["a.md"])
    [document] = desk.documents()
    desk.connections.remove(desk.notes["id"], [document["id"]])
    assert desk.found("coating fouling") == [] and desk.connections.state("default")["documents"] == []
    [done] = desk.connections.update(desk.notes["id"], paths=["a.md"])["items"]
    assert done["change"] == "unknown"  # an edit does not bring it back
    preview, _ = desk.bring(desk.notes, paths=["a.md"])
    assert preview["counts"]["new"] == 1 and desk.found("coating fouling") == [("a", "note")]


def test_a_preview_of_an_app_waits_in_the_window(desk):
    preview = desk.connections.preview(desk.notes["id"], paths=["a.md"], confirm_in_app=True)
    [waiting] = desk.connections.state("default")["previews"]
    assert waiting["id"] == preview["id"] and waiting["counts"]["new"] == 1
    assert desk.connections.waiting(preview["id"])["items"][0]["title"] == "a"
    desk.connections.dismiss(preview["id"])
    assert desk.connections.state("default")["previews"] == []
    with pytest.raises(ValueError, match="PREVIEW_CONFLICT"):
        desk.connections.waiting(preview["id"])


def test_the_window_is_told_once_of_what_an_app_sent(desk):
    told = []
    desk.connections.on_waiting = lambda: told.append(desk.connections.sent()["waiting"])
    desk.connections.pump()
    assert told == []
    preview = desk.connections.preview(desk.notes["id"], paths=["a.md"], confirm_in_app=True)
    for _ in range(3):
        desk.connections.pump()
    [[row]] = told
    assert (row["id"], row["provider"], row["counts"]["new"]) == (preview["id"], "obsidian", 1) and row["age_seconds"] < 60
    desk.connections.preview(desk.notes["id"], paths=["a.md"])  # looked at in the app itself
    desk.connections.pump()
    assert len(told) == 1
