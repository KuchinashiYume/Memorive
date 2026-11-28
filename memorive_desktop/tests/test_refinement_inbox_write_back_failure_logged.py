"""A refinement that fails and whose inbox card then cannot be closed leaves an entry in the log.

When a queued refinement fails, the queue (sessions/controller/refinement_queue.py) closes its inbox
card with the error. When closing the card failed as well, that second failure was dropped without a
trace. It is now one runtime-log error entry with the step and the kind of error; the task's end,
the queue's release of the item, the model calls and the worker are unchanged, and a log that cannot
be written changes nothing either. The queue, its lock and the task store are the real ones; the
inbox is a stand-in that refuses to close the card.
"""
from __future__ import annotations

import json

import memorive.platform.logs as logs
from tests.test_refinement_queue_late_item import Queued, request


class Refusing(Queued):
    def _inbox_refinement_call(self, method, params):
        if method == "inbox.complete_session_refinement":
            raise OSError("the inbox file is locked")
        return super()._inbox_refinement_call(method, params)


def drained(queued):
    """Run one queued item to its end; what the queue and the task store are left with."""
    queued._refinement_queue.armed = False
    queued._refinement_queue_items.add("item-1")
    queued._refinement_queue.put(request(1))
    queued._drain_refinement_queue()
    (task,) = queued._refinement_task_manager.list_jobs()
    return ((task["control_state"], task["error_code"], task["model_calls"]), queued._refinement_queue_items,
            queued._refinement_queue.empty(), queued._refinement_queue.unfinished_tasks, queued._refinement_queue_worker)


def failures(folder):
    path = folder / "log.txt"
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    return [entry for entry in map(json.loads, lines)
            if (entry.get("context") or {}).get("step") == "inbox.complete_session_refinement"]


def test_a_card_that_cannot_be_closed_after_a_failure_is_logged(tmp_path, monkeypatch):
    monkeypatch.setenv("MEMORIVE_RUNTIME_LOG_LOG_DIR", str(tmp_path / "log"))
    closed = Queued(tmp_path / "closed")
    expected = drained(closed)
    assert expected[0] == ("FAILED", "SESSION_REFINEMENT_FROZEN_SNAPSHOT_DRIFT", 0) and closed.closed_cards == ["item-1"]
    assert failures(tmp_path / "log") == []
    assert drained(Refusing(tmp_path / "refused")) == expected
    (entry,) = failures(tmp_path / "log")
    assert entry["context"]["error"] == "OSError"
    assert "locked" not in json.dumps(entry, ensure_ascii=False)  # only the kind of error


def test_a_log_that_cannot_be_written_changes_nothing_of_the_queue(tmp_path, monkeypatch):
    monkeypatch.setenv("MEMORIVE_RUNTIME_LOG_LOG_DIR", str(tmp_path / "log"))
    expected = drained(Queued(tmp_path / "closed"))

    def unwritable(*args, **kwargs):
        raise OSError("log.txt is locked")
    monkeypatch.setattr(logs, "log_error", unwritable)
    assert drained(Refusing(tmp_path / "refused")) == expected
