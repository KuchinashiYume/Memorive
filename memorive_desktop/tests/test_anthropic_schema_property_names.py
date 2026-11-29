"""Provider schema filtering preserves user-defined names and literal JSON values."""
import copy
import io
import json
from types import SimpleNamespace

import pytest

from memorive.models.gateway.providers import anthropic


def call(schema, monkeypatch):
    sent = []
    original = copy.deepcopy(schema)
    monkeypatch.setenv("SYNTHETIC_SCHEMA_KEY", "offline")
    def fake_open(request, timeout):
        sent.append(json.loads(request.data))
        reply = io.BytesIO(b'{"content":[{"type":"text","text":"ok"}]}')
        reply.headers = {}
        return reply
    monkeypatch.setattr(anthropic.urllib.request, "urlopen", fake_open)
    slot = SimpleNamespace(task_type="distill", model_id="fixture", endpoint="https://unit.invalid/messages",
                           api_key_env="SYNTHETIC_SCHEMA_KEY")
    result = anthropic.AnthropicAdapter().invoke(slot, {
        "messages": [], "output_config": {"format": {"type": "json_schema", "schema": schema}}})
    assert result["text"] == "ok" and len(sent) == 1 and schema == original
    return sent[0]["output_config"]["format"]["schema"]


@pytest.mark.parametrize("bucket", ["properties", "$defs", "definitions", "patternProperties"])
def test_schema_maps_preserve_names(bucket, monkeypatch):
    schema = {"type": "object", bucket: {"format": {"type": "string", "maxLength": 4}}}
    if bucket == "properties":
        schema["required"] = ["format"]
    filtered = call(schema, monkeypatch)
    assert filtered[bucket] == {"format": {"type": "string"}}
    assert filtered.get("required") == schema.get("required")


@pytest.mark.parametrize("key, value", [
    ("enum", [{"pattern": "checker"}]), ("const", {"format": "plain"}),
    ("default", {"maximum": 12}), ("examples", [{"minimum": 5}]),
])
def test_literals_preserve_keys(key, value, monkeypatch):
    assert call({"type": "object", key: value}, monkeypatch)[key] == value


def test_nested_schema_keywords_still_filtered(monkeypatch):
    schema = {"anyOf": [{"type": "array", "items": {"type": "string", "format": "date"}}]}
    assert call(schema, monkeypatch) == {"anyOf": [{"type": "array", "items": {"type": "string"}}]}
