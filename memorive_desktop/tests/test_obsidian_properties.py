"""The properties Memorive gives the notes it writes into an Obsidian vault (connected_notes.answer_properties,
paper_properties): which record of Memorive a note is, its state, its version, what it rests on and whether that
changed, when it was written and checked. Only keys of Memorive's own (memo_…); Zotero notes get none. Everything is
written in a temporary folder.
"""
from __future__ import annotations

import pytest

from memorive.research.workspace.service import ResearchWorkspace
from memorive.research.workspace.store import now

PAPER = "\n".join(f"{n:03d} Growth of strain K12 was measured every hour at 37 C in the same medium." for n in range(1, 41))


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


def bring_in(workspace, connection, path):
    preview = workspace.connections.preview(connection["id"], paths=[path])
    workspace.connections.commit(preview["id"], preview["preview_hash"])
    return next(d for d in workspace.store.list("connector_document", "default") if d["connection_id"] == connection["id"])


def answered(workspace, document, reviews=(), reviewed_at=None):
    """A conversation whose answer cites one excerpt of the paper."""
    with workspace.store.read() as db:
        row = db.execute("SELECT id,hash FROM chunks WHERE artifact_id=? ORDER BY line_start", (document["artifact_ids"][0],)).fetchone()
    evidence = workspace.index.read(row["id"], "default")
    thread = workspace.thread_create(title="Growth")
    question = {"id": "msg_q1", "role": "user", "text": "How fast does K12 grow?", "created_at": now(), "parent_answer_id": None}
    answer = {"id": "msg_a1", "role": "assistant", "text": "It doubles every hour [1].", "created_at": "2026-11-28T09:00:00+00:00",
              "question_id": "msg_q1", "citations": [{"id": evidence["id"], "title": "k12", "content_hash": evidence["content_hash"]}]}
    if reviews:
        answer.update(claim_reviews=[{"id": f"c{n}", "status": s} for n, s in enumerate(reviews)], reviewed_at="2026-11-28T10:00:00+00:00")
    if reviewed_at:
        answer["reviewed_at"] = reviewed_at
    workspace.store.put("thread", thread["id"], "default", dict(workspace.store.get("thread", thread["id"]), messages=[question, answer]))
    return thread["id"]


def test_an_answer_note_for_obsidian_says_what_it_is_and_rests_on(workspace, vault):
    connection = workspace.connections.save("default", "Notes", "obsidian", str(vault), writeback=True)
    document = bring_in(workspace, connection, "k12.md")
    thread_id = answered(workspace, document, reviews=("SUPPORTED", "SUPPORTED"))
    note = workspace.connections.answer(connection["id"], thread_id, "msg_a1")
    assert note["properties"] == {
        "memo_id": thread_id + "#msg_a1", "memo_kind": "answer", "memo_status": "checked", "memo_version": 1,
        "memo_basis": ["[[k12.md]]"], "memo_basis_changed": False, "memo_written": "2026-11-28", "memo_reviewed": "2026-11-28"}
    assert not note["text"].startswith("---")  # the plugin writes them as properties; the text stays the answer


@pytest.mark.parametrize("reviews, status", [((), "unchecked"), (("SUPPORTED", "PARTIAL"), "needs_review"),
                                             (("NOT_REVIEWED",), "unchecked"), (("SUPPORTED", "CONFLICT"), "needs_review")])
def test_the_state_of_an_answer_note_follows_its_claim_checks(workspace, vault, reviews, status):
    connection = workspace.connections.save("default", "Notes", "obsidian", str(vault), writeback=True)
    thread_id = answered(workspace, bring_in(workspace, connection, "k12.md"), reviews)
    properties = workspace.connections.answer(connection["id"], thread_id, "msg_a1")["properties"]
    # A date only for checks that were made: claims never checked give no review date.
    assert properties["memo_status"] == status and ("memo_reviewed" in properties) == (status != "unchecked")


def test_a_checked_answer_changed_afterwards_has_no_review_date(workspace, vault):
    # Revised, edited or restored after its check: the claim checks are gone, reviewed_at stays on the message.
    connection = workspace.connections.save("default", "Notes", "obsidian", str(vault), writeback=True)
    thread_id = answered(workspace, bring_in(workspace, connection, "k12.md"), reviewed_at="2026-11-28T10:00:00+00:00")
    properties = workspace.connections.answer(connection["id"], thread_id, "msg_a1")["properties"]
    assert properties["memo_status"] == "unchecked" and "memo_reviewed" not in properties


def test_a_changed_source_is_said_in_the_properties(workspace, vault):
    connection = workspace.connections.save("default", "Notes", "obsidian", str(vault), writeback=True)
    thread_id = answered(workspace, bring_in(workspace, connection, "k12.md"))
    (vault / "k12.md").write_bytes((PAPER + "\nA line added later.").encode("utf-8"))
    properties = workspace.connections.answer(connection["id"], thread_id, "msg_a1")["properties"]
    assert properties["memo_basis_changed"] is True and properties["memo_basis"] == ["k12"]


def test_a_results_note_for_obsidian_names_the_paper_and_its_version(workspace, vault):
    connection = workspace.connections.save("default", "Notes", "obsidian", str(vault), writeback=True)
    document = bring_in(workspace, connection, "k12.md")
    plan = workspace.connections.writeback_prepare(connection["id"], document["id"], "Memorive/k12 (Memo).md")
    assert plan["properties"] == {"memo_id": document["id"], "memo_kind": "paper", "memo_status": "active",
                                  "memo_version": document["fingerprint"][:12], "memo_basis": ["[[k12.md]]"],
                                  "memo_basis_changed": False, "memo_written": plan["created_at"][:10]}
    assert "memo_id" not in plan["text"]


def test_zotero_notes_get_no_properties(workspace, vault):
    connection = workspace.connections.save("default", "Library", "zotero", str(vault), writeback=True)
    preview = workspace.connections.preview(connection["id"], items=[{"title": "K12", "item_key": "ABCD1234", "path": str(vault / "k12.md")}])
    workspace.connections.commit(preview["id"], preview["preview_hash"])
    document = next(d for d in workspace.store.list("connector_document", "default") if d["connection_id"] == connection["id"])
    thread_id = answered(workspace, document)
    assert "properties" not in workspace.connections.answer(connection["id"], thread_id, "msg_a1")
    assert "properties" not in workspace.connections.answer(connection["id"], thread_id, "msg_a1", format="html")
