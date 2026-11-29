"""A refused worker launch cannot leave a research request queued forever."""
import threading
from types import SimpleNamespace
import pytest
from memorive.research.briefing.jobs import AIBriefing
from memorive.research.common import read
from test_research_opportunities import research, answer_from_prompt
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


def test_opportunity_worker_start_failure(research, monkeypatch):
    runtime = research.make(answer_from_prompt)
    check_launch(runtime, lambda rid: runtime.opportunities.call("opportunities.find", {"request_id":rid}), monkeypatch)
    assert runtime.host.service.prompts == []


def test_briefing_worker_start_failure(research, monkeypatch):
    runtime = research.make(answer_from_prompt)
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
