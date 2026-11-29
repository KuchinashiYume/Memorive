import pytest

from tests.test_developer_access import client, desk


@pytest.mark.parametrize("temporary", [True, False])
def test_question_job_events_follow_conversation_visibility(desk, monkeypatch, temporary):
    ws = desk.ws
    monkeypatch.setattr(ws, "_answer", lambda *args: None)
    thread = ws.thread_create(temporary=temporary)
    job = ws.ask(thread["id"], "Synthetic question", "example-question")
    ws.futures[job["id"]].result(timeout=10)
    ws.cancel(job["id"])
    with ws.store.read() as db:
        recorded = db.execute(
            "SELECT COUNT(*) FROM events WHERE event='MEMO_PUBLIC_JOB' AND object_id=?",
            (job["id"],),
        ).fetchone()[0]
    assert recorded == (0 if temporary else 2), "job event visibility"
    assert ws.job_status(job["id"])["status"] == "CANCELLED"


@pytest.mark.parametrize("temporary", [True, False])
def test_earlier_job_notifications_use_the_current_conversation(desk, monkeypatch, temporary):
    ws = desk.ws
    monkeypatch.setattr(ws, "_answer", lambda *args: None)
    thread = ws.thread_create(temporary=temporary)
    job = ws.ask(thread["id"], "Synthetic question", "older-question")
    ws.futures[job["id"]].result(timeout=10)
    who = client(desk, "events")
    cursor = ws.developer.call(who, "memo.events")["next_cursor"]
    with ws.store.tx() as db:
        ws.store.event("MEMO_PUBLIC_JOB", job["id"], {"project": "default", "kind": "job"}, db)
    page = ws.developer.call(who, "memo.events", {"cursor": cursor})
    assert [row["id"] for row in page["events"]] == ([] if temporary else [job["id"]]), "job event visibility"
    assert page["next_cursor"] > cursor and not page["has_more"]
