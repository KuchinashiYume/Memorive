"""When a session refinement fails, its worker marks the task FAILED. If that write fails too (the task store's
disk is full, say), the task stays RUNNING and its card stays 处理中 until the next start; nothing said so.
One log entry now names the step and the exception class, without paths or conversation text, and the
worker still ends as before, also when the log cannot be written.
"""
from __future__ import annotations

import json
from collections import defaultdict

import pytest

from memorive.platform import logs
from test_refinement_start_failure import Queued

SECRET = "C:/Users/someone/private conversation.json"
STEP = "_run_refinement_task/记为失败"


class _Page(Queued):
    def __init__(self, root):
        super().__init__(root)
        self._metrics = defaultdict(int)
        self._refinement_lifecycle_observer = None

    def _inbox_refinement_call(self, method, params):
        return None


def _running_task(tmp_path, monkeypatch):
    page = _Page(tmp_path / "refinement")
    task = page._ensure_refinement_queue_task({
        "item_id": "item-1", "display_name": "A conversation", "local_projection_id": "conversation-1",
        "source_snapshot_sha256": "1" * 64, "selected_profile_ref": "model", "message_count": 1})

    def store_full(job_id, **params):
        raise OSError("No space left on device: " + SECRET)

    monkeypatch.setattr(page._refinement_task_manager, "fail_session_refinement_task", store_full)
    return page, task["job_id"]


@pytest.mark.parametrize("logging_fails", [False, True])
def test_a_failed_task_writeback_after_a_failed_refinement_is_logged(tmp_path, monkeypatch, logging_fails):
    page, job_id = _running_task(tmp_path, monkeypatch)
    entries = []

    def log_error(module, event, *, context=None, reason=None):
        entries.append((module, event, context))
        if logging_fails:
            raise OSError("log disk full")

    monkeypatch.setattr(logs, "log_error", log_error)
    # The messages do not match the snapshot the task was queued with: the worker fails the run.
    page._run_refinement_task(job_id=job_id, projection_id="conversation-1", snapshot_sha256="1" * 64,
                              messages=[{"role": "user", "content": "hello"}], source_binding={}, settings={})

    assert page._metrics["refinement_tasks_failed"] == 1
    assert page._refinement_task_manager.get_session_refinement_task(job_id)["control_state"] == "RUNNING"
    assert job_id not in page._refinement_workers
    written = [entry for entry in entries if entry[2].get("step") == STEP]
    assert len(written) == 1
    module, event, context = written[0]
    assert module == "RefinementTasks"
    assert context == {"step": STEP, "error": "OSError"}
    assert SECRET not in event + json.dumps(context, ensure_ascii=False)
