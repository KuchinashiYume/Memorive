"""A job forgotten while saved responses are looked up cannot abort other recovery."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from tests.test_knowledge_drafts import workspace


@pytest.mark.parametrize("when", ["before_lookup", "during_lookup", "changed_snapshot", "ordinary"])
def test_continues_after_stale_recovery_target(workspace, monkeypatch, when):
    threads = [workspace.thread_create() for _ in range(2)]
    rows = []
    for n, thread in enumerate(threads):
        identity = f"recovery-{n}"
        rows.append(workspace.store.put("job", identity, "default", {
            "status": "INTERRUPTED", "thread_id": thread["id"], "project": "default",
            "kind": "chat", "question_message": {"text": f"fixture {n}"},
            "artifact_ids": [], "model_snapshot": {"call": n}}))
    workspace.interrupted_during_model_call = [r["id"] for r in rows]
    dispatched = []
    monkeypatch.setattr(workspace.pool, "submit",
                        lambda fn, ws, identity, *args, **kwargs: dispatched.append((identity, kwargs["received"])))
    entered, release = Event(), Event()
    def stored(snapshot):
        if snapshot["call"] == 0 and when in {"during_lookup", "changed_snapshot"}:
            entered.set()
            assert release.wait(10)
        return {"reply": snapshot["call"]}
    def forget():
        workspace.thread_forget(threads[0]["id"], threads[0]["revision"])
    if when == "before_lookup":
        forget()
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(workspace.finish_answers_received_before_restart, stored)
        if when in {"during_lookup", "changed_snapshot"}:
            try:
                assert entered.wait(10)
                if when == "during_lookup":
                    forget()
                else:
                    job = workspace.job_status(rows[0]["id"])
                    workspace.store.put("job", rows[0]["id"], "default", dict(job, model_snapshot={"call": 2}))
            finally:
                release.set()
        task.result(timeout=15)
    expected = [0, 1] if when == "ordinary" else [1]
    assert dispatched == [(rows[n]["id"], ({"call": n}, {"reply": n})) for n in expected]
    if when == "changed_snapshot":
        assert workspace.job_status(rows[0]["id"])["status"] == "INTERRUPTED"
