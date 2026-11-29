"""A completed model reply remains accountable if the response cache is unavailable."""
import json
import logging

from memorive.platform.logs import extract_module_logs
from tests.test_gateway_broken_cache_entry import sample_gateway


def test_a_completed_call_with_an_unwritable_cache_is_returned_and_accounted(tmp_path, monkeypatch, caplog):
    gateway, sent = sample_gateway(tmp_path, monkeypatch)
    gateway.cache.cache_dir.write_bytes(b"an old ordinary file where the cache directory should be")
    payload = {"messages": [{"role": "user", "content": "private sample content"}]}
    with caplog.at_level(logging.WARNING):
        reply = gateway.call("verify", payload)
    assert reply == {"model": "sample", "text": "回答", "prompt_version": None,
                     "usage": {"prompt_tokens": 8, "completion_tokens": 2, "total_tokens": 10}}
    assert sent == [("verify", payload)]
    entries = [json.loads(row) for row in extract_module_logs("MODEL_GATEWAY", log_path=tmp_path / "logs" / "log.txt")]
    assert len(entries) == 1 and entries[0]["data"]["cache_hit"] is False
    assert entries[0]["data"]["tokens"]["total"] == 10
    assert "cache" in caplog.text.lower() and "private sample content" not in caplog.text
    assert gateway.cache.cache_dir.is_file()
