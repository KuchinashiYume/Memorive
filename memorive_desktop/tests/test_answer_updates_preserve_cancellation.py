"""A progress write cannot revive a question the user has just cancelled."""
from threading import Event, Thread

import pytest

from memorive.research.workspace.answering import AnswerJob
from tests.test_research_qa_flow import Model, _ask, _finish, setup


@pytest.mark.parametrize("stage", ["response_contract", "no_source", "agent_handoff"])
def test_cancellation_racing_progress_write(setup, monkeypatch, stage):
    model = Model()
    workspace, tid, aid = setup(model)
    if stage == "no_source":
        monkeypatch.setattr(workspace.index, "unavailable_derived", lambda *a: {aid: {"reason": "fixture"}})
        monkeypatch.setattr(workspace.index, "search", lambda *a, **k: {"results": []})
    if stage == "agent_handoff":
        original_catalog = workspace.catalog
        monkeypatch.setattr(workspace, "catalog", lambda: [*original_catalog(), {
            **original_catalog()[0], "profile_kind": "CLI", "profile_ref": "synthetic-agent"}])
        workspace.agent_model = model
    write_started, cancel_attempted, cancelled = Event(), Event(), Event()
    put = workspace.store.put
    def instrument(kind, identity, project, value, **kwargs):
        target = (("response_contract" in value) if stage == "response_contract" else
                  ("evidence_coverage" in value and "response_contract" not in value) if stage == "no_source" else
                  value.get("progress") == "AGENT_RUNNING")
        if kind == "job" and target and not write_started.is_set():
            write_started.set()
            # Outside a transaction cancellation can finish before this old projection lands.
            # Inside a transaction let that write finish, then cancellation gets the writer.
            assert (cancel_attempted if kwargs.get("db") is not None else cancelled).wait(15)
        return put(kind, identity, project, value, **kwargs)
    monkeypatch.setattr(workspace.store, "put", instrument)
    if stage == "no_source":
        on_failure = AnswerJob.record_failure
        def after_no_source(job, exc):
            if write_started.is_set():
                assert cancelled.wait(15)
            return on_failure(job, exc)
        monkeypatch.setattr(AnswerJob, "record_failure", after_no_source)
    keep = AnswerJob.keep_sent_request
    def after_cancel(job):
        assert cancelled.wait(15)
        return keep(job)
    monkeypatch.setattr(AnswerJob, "keep_sent_request", after_cancel)
    if stage == "agent_handoff":
        job_id = workspace.ask(tid, "Compare the examples", "synthetic-req", artifact_ids=[aid],
                               agent_profile_ref="synthetic-agent")["id"]
    else:
        job_id = _ask(workspace, tid, aid, wait=False)
    def cancel():
        cancel_attempted.set()
        try:
            workspace.cancel(job_id)
        finally:
            cancelled.set()
    assert write_started.wait(15)
    worker = Thread(target=cancel)
    worker.start()
    worker.join(20)
    assert not worker.is_alive()
    _finish(workspace)
    job = workspace.job_status(job_id)
    assert (job["status"], job["cancel_requested"]) == ("CANCELLED", True)
    assert not model.called.is_set()
