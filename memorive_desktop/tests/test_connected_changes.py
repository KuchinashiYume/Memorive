"""A connected app's papers change (research/workspace/connections.py): an edited note, a new annotation, a renamed file. What
was brought in is read again; what stayed the same keeps its excerpts, so the answers that cite it still open it.
"""
from __future__ import annotations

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
