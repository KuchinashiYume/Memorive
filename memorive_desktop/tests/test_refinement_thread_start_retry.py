"""A queued conversation task can start again after the runtime cannot start its thread."""
from types import SimpleNamespace

import pytest

from memorive.sessions.controller import SessionProductError, SessionsProductController
from memorive.sessions.controller import refinement_tasks
from test_session_refinement_tasks import (
    ATTEMPT_ROOT, LOCAL_PROFILE_REF, _FacadeService, _LocalModelRegistry, _SessionsService,
    _FakeExistingConversationRefinementChannel, _browser_bundle, _current_task,
)


def test_start_failure_leaves_the_frozen_job_retryable(tmp_path, monkeypatch):
    manager = _current_task(tmp_path, _FacadeService(tmp_path / "jobs"))
    channel = _FakeExistingConversationRefinementChannel()
    ctrl = SessionsProductController(
        _SessionsService(), object(), ATTEMPT_ROOT / "contracts" / "analysis", tmp_path / "fixtures",
        tmp_path / "state", source_roots={"codex_home": tmp_path / "cli-1", "claude_home": tmp_path / "cli-2"},
        local_model_registry=_LocalModelRegistry(), conversation_refinement_channel=channel,
        refinement_task_manager=manager,
    )
    ctrl.import_browser_bundle(_browser_bundle())
    row = ctrl.call("sessions.list", {"source": "deepseek"})["rows"][0]
    key = row["local_projection_id"]
    _, messages, _, digest = ctrl._refinement_input(key)
    task = manager._refinement_store.create_task(display_name="synthetic task", local_projection_id=key,
        source_snapshot_sha256=digest, selected_profile_ref=LOCAL_PROFILE_REF, message_count=len(messages))
    job_id = task["job_id"]
    attempts = []

    class Worker:
        def __init__(self, *, target, kwargs, name, daemon):
            self.kwargs = kwargs

        def start(self):
            attempts.append(self)
            if len(attempts) == 1:
                raise RuntimeError("synthetic thread startup failure")

    monkeypatch.setattr(refinement_tasks, "threading", SimpleNamespace(Thread=Worker))
    with pytest.raises(RuntimeError, match="^synthetic thread startup failure$"):
        ctrl.call("sessions.refinement_start", {"job_id": job_id})
    assert manager.get_session_refinement_task(job_id)["control_state"] == "QUEUED"
    start = ctrl.call("sessions.refinement_start", {"job_id": job_id})
    assert start["status"] == "TASK_STARTED" and start["source_snapshot_sha256"] == digest
    assert len(attempts) == 2 and attempts[1].kwargs["messages"] == messages and not channel.requests
    with pytest.raises(SessionProductError, match="^SESSION_REFINEMENT_TASK_ALREADY_STARTING$"):
        ctrl.call("sessions.refinement_start", {"job_id": job_id})
    assert len(attempts) == 2
