"""Conversation excerpts use the original offset when matching a folded search term."""
import pytest
from test_chat_files import data_root, ws


@pytest.mark.parametrize("indexed", [False, True])
@pytest.mark.parametrize("prefix, original, query", [
    ("ß" * 70, "Needle", "needle"),
    ("ﬃ" * 70, "Straße", "strasse"),
    ("X" * 70, "Plain", "plain"),
    ("z" * 70, "ß", "s"),
])
def test_search_excerpt_uses_source_characters(ws, indexed, prefix, original, query):
    thread = ws.thread_create(title="Title")
    body = ws.store.get("thread", thread["id"])
    message = prefix + original + " suffix"
    body["messages"] = [{"id":"answer-1","role":"assistant","text":message}]
    ws.store.put("thread", thread["id"], "default", body)
    with ws.store.tx() as db:
        db.execute("UPDATE conversation_migration SET complete=? WHERE id=1", (indexed,))
    page = ws.conversations.page(project="default", query=query)
    [found] = page["threads"]
    assert found["matching_answer_ids"] == ["answer-1"]
    assert found["excerpt"] == prefix[-24:] + original + " suffix"
