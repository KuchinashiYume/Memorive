"""An incomplete research runtime must leave no ownerless background indexer."""
from threading import Event, Thread
from types import SimpleNamespace
import json
import pytest
from memorive.research.discovery import indexing
from memorive.research.runtime import ResearchRuntime


@pytest.mark.parametrize("problem", ["old_state", "schedule_thread"])
def test_failed_initialization_leaves_background_workers_stopped(tmp_path, monkeypatch, problem):
    host = SimpleNamespace(profile_path=lambda name: tmp_path / name)
    started, finished = Event(), Event()
    owners = []
    def background(owner):
        owners.append(owner)
        started.set()
        owner.index_stop.wait(8)
        finished.set()
    original_start = Thread.start
    def start(worker):
        if worker.name == "desktop-passive-discovery" and problem == "schedule_thread":
            raise RuntimeError("synthetic scheduler thread limit")
        result = original_start(worker)
        if worker.name == "desktop-work-identity-index":
            assert started.wait(4)
        return result
    monkeypatch.setattr(indexing, "loop", background)
    monkeypatch.setattr(Thread, "start", start)
    if problem == "old_state":
        path = host.profile_path("WORKSPACE") / "research" / "runs" / ("research-" + "0"*24) / "state.json"
        path.parent.mkdir(parents=True)
        path.write_bytes(b"{")
    try:
        with pytest.raises(json.JSONDecodeError if problem == "old_state" else RuntimeError):
            ResearchRuntime(host)
        assert not owners or owners[0].index_stop.is_set() and finished.wait(4)
        if problem == "old_state":
            assert path.read_bytes() == b"{"
    finally:
        for owner in owners:
            owner.index_stop.set()
            owner.index_thread.join(timeout=4)
