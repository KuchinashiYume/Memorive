"""A delayed event-pump snapshot cannot reverse a newer result from the page's fallback poll."""
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

from memorive.desktop.api.page_events import PageEventsMixin


def test_delayed_core_snapshot_never_republishes_the_same_terminal_transition():
    api = PageEventsMixin()
    api._core_event_fingerprint = None
    api._core_event_revision = 0
    early_read = threading.Event()
    release_read = threading.Event()
    local = threading.local()
    lock = threading.Lock()

    class ObservedLock:
        def __enter__(self):
            # If polls serialize their reads, let the first finish once the second reaches the lock.
            if getattr(local, "role", None) == "later" and lock.locked():
                release_read.set()
            lock.acquire()

        def __exit__(self, *_):
            lock.release()

    def listed(method, params):
        assert (method, params) == ("list_jobs", {})
        role = getattr(local, "role", "initial")
        state = "RUNNING" if role in ("initial", "early") else "SUCCEEDED"
        if role == "early":
            early_read.set()
            assert release_read.wait(8)
        return {"jobs": [dict(job_id="job-P1", job_type="Core", attempt_id="attempt-1",
                              control_state=state, observed_version=1 if state == "RUNNING" else 2)]}

    api._core_event_lock = ObservedLock()
    api._service = SimpleNamespace(call=listed)
    assert api.core_event_poll({})["baseline"]

    def poll(role):
        local.role = role
        try:
            return api.core_event_poll({})
        finally:
            if role == "later":
                release_read.set()

    with ThreadPoolExecutor(max_workers=2) as workers:
        early = workers.submit(poll, "early")
        assert early_read.wait(8)
        later = workers.submit(poll, "later")
        first, second = early.result(timeout=10), later.result(timeout=10)
    final = poll("latest")
    received = [p for r in (first, second, final) for p in r["terminal_presentations"]]
    assert len(received) == 1 and received[0]["reason_code"] == "JOB_TERMINAL_SUCCESS"
    assert not final["changed"] and final["revision"] == 1
    assert final["snapshot"]["jobs"][0]["control_state"] == "SUCCEEDED"
