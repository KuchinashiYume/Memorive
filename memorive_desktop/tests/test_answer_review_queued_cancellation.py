import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from memorive.research.workspace.answer_evidence import AnswerEvidence
from memorive.research.workspace.service import ResearchWorkspace
from memorive.research.workspace.store import Store


@pytest.mark.parametrize("cancel", [True, False])
def test_review_does_not_replace_a_committed_cancellation(tmp_path, monkeypatch, cancel):
    store = Store(tmp_path)
    entered, release = threading.Event(), threading.Event()
    calls = []
    def model(**kwargs):
        calls.append(kwargs["job_id"])
        raise ValueError("SYNTHETIC_MODEL_FAILURE")
    ws = SimpleNamespace(store=store, closed=False, model=model, settings=lambda: {})
    review = AnswerEvidence(ws)
    option = {"profile_ref": "sample-model", "binding_hash": "version", "model_name": "fixture"}
    def bound(*args):
        entered.set()
        assert release.wait(5)
        return {"review_options": [option]}
    monkeypatch.setattr(review, "_bound", bound)
    from memorive.research.workspace import answer_evidence
    monkeypatch.setattr(answer_evidence, "request_chars", lambda *args: 20000)
    identity = "job-review-synthetic"
    store.put("job", identity, "project", {"status":"QUEUED", "kind":"answer_review", "project":"project",
        "thread_id":"thread", "answer_id":"answer", "expected_binding":"frozen",
        "profile":option, "claim_ids":["c"], "cancel_requested":False})
    with ThreadPoolExecutor(1) as executor:
        future = executor.submit(review._run_review, identity, {"claims":[{"id":"c"}], "evidence":[]})
        try:
            assert entered.wait(5)
            if cancel:
                assert ResearchWorkspace.cancel(ws, identity)["status"] == "CANCELLED"
        finally:
            release.set()
        future.result(8)
    final = store.get("job", identity)
    assert (final["status"], final["cancel_requested"], calls) == (
        ("CANCELLED", True, []) if cancel else ("ERROR", False, [identity])), "cancelled review dispatched"
