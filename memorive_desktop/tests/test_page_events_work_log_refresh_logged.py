"""A work log that cannot be refreshed after a refinement event leaves an entry in the log.

After a refinement's state, its queue card or its draft changes, the desktop (desktop/api/page_events.py)
refreshes the work log and then asks the open pages to refresh. A work log refresh that failed was
dropped without a trace; it is now one runtime-log error entry naming the step and the kind of error.
Everything else the event does (messages, the draft put in the library, the pages' refresh, the desk
assistant) happens as before, and a log that cannot be written changes nothing either. The event
handlers are the real ones; the work log, the pages and the stores are stand-ins that count calls.
"""
from __future__ import annotations

import json

import pytest

import memorive.platform.logs as logs
from memorive.desktop.api.page_events import PageEventsMixin


class Calls:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def __getattr__(self, name):
        def call(*args):
            self.calls.append((name, args))
            if self.fail:
                raise OSError("work log file is locked")
        return call


class Desktop(PageEventsMixin):
    def __init__(self, failing_work_log):
        self._messages, self._library, self._window = Calls(), Calls(), Calls()
        self._work_log = Calls(fail=failing_work_log)
        self._desk_assistant = object()
        self.bootstraps = 0

    def assistant_bootstrap(self, params):
        self.bootstraps += 1

    def seen(self):
        return self._messages.calls, self._library.calls, self._window.calls, self.bootstraps


EVENTS = [("_on_refinement_lifecycle", {"job_id": "job-1", "control_state": "FAILED"}, "refinement_lifecycle"),
          ("_on_refinement_queue_projection", {"item_id": "item-1", "state": "DONE"}, "refinement_queue"),
          ("_on_refinement_result", {"draft_id": "draft-1"}, "refinement_result")]


def logged(folder):
    path = folder / "log.txt"
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    return [entry["context"] for entry in map(json.loads, lines)
            if str((entry.get("context") or {}).get("step", "")).startswith("work_log.refresh")]


@pytest.mark.parametrize("handler, event, after", EVENTS)
def test_a_work_log_refresh_that_fails_is_logged_and_the_event_goes_on(tmp_path, monkeypatch, handler, event, after):
    monkeypatch.setenv("MEMORIVE_RUNTIME_LOG_LOG_DIR", str(tmp_path / "log"))
    working, failing = Desktop(False), Desktop(True)
    getattr(working, handler)(event)
    getattr(failing, handler)(event)
    assert failing.seen() == working.seen() and failing._work_log.calls == working._work_log.calls
    assert logged(tmp_path / "log") == [{"step": f"work_log.refresh after {after}", "error": "OSError"}]


@pytest.mark.parametrize("handler, event, after", EVENTS)
def test_a_log_that_cannot_be_written_changes_nothing_of_the_event(tmp_path, monkeypatch, handler, event, after):
    monkeypatch.setenv("MEMORIVE_RUNTIME_LOG_LOG_DIR", str(tmp_path / "log"))
    working, failing = Desktop(False), Desktop(True)

    def unwritable(*args, **kwargs):
        raise OSError("log.txt is locked")
    monkeypatch.setattr(logs, "log_error", unwritable)
    getattr(working, handler)(event)
    getattr(failing, handler)(event)
    assert failing.seen() == working.seen()
