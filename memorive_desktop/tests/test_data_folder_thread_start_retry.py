"""A rejected worker launch must leave the desktop's check/rebuild command retryable."""
from threading import Event, Thread
import pytest
from test_data_folder_calls import workspace


@pytest.mark.parametrize("check", [False, True])
def test_retry_a_rejected_index_worker_start(workspace, monkeypatch, check):
    started, finished = Event(), Event()
    attempts = []
    real_start = Thread.start
    run = workspace.data_folder._run
    def fail_first(worker):
        if worker.name == "memo-rebuild-index":
            attempts.append(worker)
            if len(attempts) == 1:
                raise RuntimeError("synthetic thread limit")
        return real_start(worker)
    def observe(mode):
        started.set()
        try:
            return run(mode)
        finally:
            finished.set()
    monkeypatch.setattr(workspace.data_folder, "_run", observe)
    monkeypatch.setattr(Thread, "start", fail_first)
    with pytest.raises(RuntimeError, match="synthetic thread limit"):
        workspace.call("memo.rebuild_index", {"check":check}, desktop=True)
    current = workspace.call("memo.memory_folder", {}, desktop=True)["rebuild"]
    assert current is None or current["state"] not in {"WAITING", "RUNNING"}
    retry = workspace.call("memo.rebuild_index", {"check":check}, desktop=True)
    assert retry["check"] is check and started.wait(5) and finished.wait(10)
    assert len(attempts) == 2
    assert workspace.call("memo.memory_folder", {}, desktop=True)["rebuild"]["state"] == "DONE"
