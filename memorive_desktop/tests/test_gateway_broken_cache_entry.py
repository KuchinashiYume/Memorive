"""Broken disposable cache entries should use the usual authorized gateway path."""
import json

import pytest

from memorive.models.gateway.gateway import ModelGateway
from memorive.platform.logs import extract_module_logs


def sample_gateway(tmp_path, monkeypatch):
    config = tmp_path / "models.yaml"
    config.write_text("slots:\n  verify:\n    enabled: true\n    provider: ollama\n    model_id: sample\n", encoding="utf-8")
    monkeypatch.setenv("MEMORIVE_MODEL_GATEWAY_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("MEMORIVE_RUNTIME_LOG_LOG_DIR", str(tmp_path / "logs"))
    gateway = ModelGateway(config, tmp_path / "prompts")
    sent = []

    def dispatch(task, payload):
        sent.append((task, payload))
        return {"model": "sample", "text": "回答", "usage": {"prompt_tokens": 8, "completion_tokens": 2, "total_tokens": 10}}

    monkeypatch.setattr(gateway.router, "dispatch", dispatch)
    return gateway, sent


@pytest.mark.parametrize("broken", [b"\xff", b"true", b"0", b"[]", b'"old string"', b'{"broken"'])
def test_unusable_cache_value_is_refreshed_and_then_served_locally(tmp_path, monkeypatch, broken):
    gateway, sent = sample_gateway(tmp_path, monkeypatch)
    payload = {"messages": [{"role": "user", "content": "fixture"}]}
    cache_file = gateway.cache._path(gateway.cache.key("verify", "sample", None, payload))
    cache_file.parent.mkdir()
    cache_file.write_bytes(broken)
    fresh = gateway.call("verify", payload)
    cached = gateway.call("verify", payload)
    assert fresh == cached == json.loads(cache_file.read_bytes())
    assert fresh["text"] == "回答"
    assert sent == [("verify", payload)]
    entries = [json.loads(row) for row in extract_module_logs("MODEL_GATEWAY", log_path=tmp_path / "logs" / "log.txt")]
    assert [r["data"]["cache_hit"] for r in entries] == [False, True]
    assert all(r["data"]["tokens"]["total"] == 10 for r in entries)


def test_existing_mapping_including_older_provider_fields_round_trips(tmp_path, monkeypatch):
    gw, sent = sample_gateway(tmp_path, monkeypatch)
    payload = {"messages": []}
    key = gw.cache.key("verify", "sample", None, payload)
    old = {"text": "archived reply", "legacy_marker": "v1"}
    gw.cache.put(key, old)
    assert gw.call("verify", payload) == old
    assert sent == []
