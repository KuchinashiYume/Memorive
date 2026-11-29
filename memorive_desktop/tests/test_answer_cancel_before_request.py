"""A cancel or restart before a model request is frozen prevents its dispatch."""
from threading import Event

import pytest

from memorive.research.workspace.answering import AnswerJob
from tests.test_research_qa_flow import Model, _answers, _ask, _finish, setup


@pytest.mark.parametrize("action", ["cancel", "restart", "proceed"])
def test_stop_before_answer_request(setup, monkeypatch, action):
    model = Model()
    workspace, thread_id, material_id = setup(model)
    entered, proceed = Event(), Event()
    keep = AnswerJob.keep_sent_request
    def paused(job):
        entered.set()
        assert proceed.wait(15)
        return keep(job)
    monkeypatch.setattr(AnswerJob, "keep_sent_request", paused)
    job_id = _ask(workspace, thread_id, material_id, wait=False)
    try:
        assert entered.wait(15)
        if action == "cancel":
            workspace.cancel(job_id)
        elif action == "restart":
            workspace._recover_after_restart()
    finally:
        proceed.set()
    _finish(workspace)
    job = workspace.job_status(job_id)
    assert job["status"] == {"cancel": "CANCELLED", "restart": "INTERRUPTED", "proceed": "COMPLETE"}[action]
    assert model.called.is_set() is (action == "proceed")
    assert bool(_answers(workspace, thread_id)) is (action == "proceed")
    assert "sent_request" not in job
