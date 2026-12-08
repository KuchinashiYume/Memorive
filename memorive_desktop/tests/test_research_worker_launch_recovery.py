"""A refused worker launch cannot leave a research request queued forever."""
import threading
from types import SimpleNamespace
import pytest
from memorive.research.briefing.jobs import AIBriefing
from memorive.research.common import read
from test_research_discovery_feedback import api, discovery


def check_launch(runtime, start, monkeypatch):
    attempts = []
    def refuse(thread):
        attempts.append(thread.name)
        raise RuntimeError("synthetic thread start failure")
    with monkeypatch.context() as patch:
        patch.setattr(threading.Thread, "start", refuse)
        with pytest.raises(RuntimeError, match="synthetic thread start failure"):
            start("rejected-1")
        [path] = list((runtime.root / "runs").glob("*/state.json"))
        state = read(path)
        assert state["status"] == "FAILED"
        assert state["stage"] == "STOPPED" and state["failed_stage"] == "WAITING"
        assert state["error_code"] and state["finished_at"]
        assert state.get("model_calls", 0) == state.get("paid_model_calls", 0) == 0
        assert not runtime.has_active_run()
        assert start("rejected-1")["status"] == "FAILED"
        assert len(attempts) == 1
        with pytest.raises(RuntimeError, match="synthetic thread start failure"):
            start("rejected-2")
    assert len(attempts) == 2 and not runtime.has_active_run()


def test_discovery_worker_start_failure(discovery, monkeypatch):
    host, _ = discovery
    runtime = host._research
    check_launch(runtime, lambda rid: runtime.start(kind="discovery", request_id=rid, topic="Synthetic workflow", count=2), monkeypatch)


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    """A research runtime whose settings service answers the few calls a start makes."""
    from memorive.research import runtime as research_runtime
    from memorive.research.briefing import jobs
    from memorive.research.reports import models as report_models
    monkeypatch.setattr(jobs, "workspace_settings", lambda host: {"profile_ref": "api:chat"})
    monkeypatch.setattr(report_models, "catalog", lambda runtime, capability="CHAT": [{"profile_ref": "api:chat", "eligible": True}])
    answers = {"settings.get_state": {"settings": {"preferences": {"language": "zh-CN"}}, "revision": 0},
               "settings.external_sources_get": {"literature": {"selected": []}}, "settings.research_get": {"config": {}}}
    def call(method, params):
        if method not in answers:
            raise AssertionError(method)
        return answers[method]
    r = research_runtime.ResearchRuntime.__new__(research_runtime.ResearchRuntime)
    r.root = tmp_path / "WORKSPACE" / "research"
    r.root.mkdir(parents=True, exist_ok=True)
    r.lock, r.stop, r.closed, r.current, r.thread, r._node_progress_live = threading.RLock(), threading.Event(), False, None, None, {}
    r.host = SimpleNamespace(service=SimpleNamespace(call=call), notify_window=lambda name: None,
                             messages=SimpleNamespace(post_event=lambda event: ["message-1"]),
                             profile_path=lambda area: tmp_path / area)
    return r


def test_briefing_worker_start_failure(runtime, monkeypatch):
    briefing = AIBriefing(runtime)
    frozen = []
    original = runtime.host.service.call
    def service(method, params):
        if method == "settings.user_get":
            return {"revision":0, "config":{"answer_style":"professional"}}
        if method == "settings.ai_briefing_freeze":
            frozen.append(params["run_id"])
            return {"profile_ref":"api:stub","snapshot_id":params["run_id"],"profile_kind":"API"}
        return original(method, params)
    monkeypatch.setattr(runtime.host, "service", SimpleNamespace(call=service))
    monkeypatch.setattr(briefing, "config_get", lambda:{
        "config":{"focus":"","sources":["openai_news"]}, "effective_model":{"profile_ref":"api:stub","binding_hash":"b"*64},
        "effective_window":{"start":"2026-11-20","end":"2026-11-21","zone":"UTC+09:00"}})
    check_launch(runtime, lambda rid: briefing.call("ai.generate", {"request_id":rid}), monkeypatch)
    assert len(frozen) == 2
