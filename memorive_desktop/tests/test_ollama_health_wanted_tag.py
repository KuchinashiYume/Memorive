"""The local embedding availability check must ask for the exact tag used in the request."""
from io import BytesIO
import json
from types import SimpleNamespace

import pytest
from memorive.models.gateway.gateway import ModelGateway
from memorive.models.gateway.providers import ollama


@pytest.mark.parametrize("requested,returned,ready", [
    ("example:fixed", "example:fixed", True),
    ("example:latest", "example", True),
    ("example", "example:other", False),
    ("example:fixed", "example:other", False),
    ("example", "example:latest", True),
    ("example", "unrelated:latest", False),
    ("example", None, False),
])
def test_only_the_requested_installed_variant_is_ready(monkeypatch, requested, returned, ready):
    calls = []
    def local_reply(req, *, timeout):
        calls.append((req.full_url, req.get_method(), req.data))
        rows = [{"name":returned}] if returned else []
        return BytesIO(json.dumps({"models":rows}).encode())
    monkeypatch.setattr(ollama.urllib.request, "urlopen", local_reply)
    slot = SimpleNamespace(provider="ollama", enabled=True, model_id=requested,
                           endpoint="http://127.0.0.1:11434/api/embed")
    gateway = ModelGateway.__new__(ModelGateway)
    gateway.config = SimpleNamespace(slot=lambda _: slot)
    result = gateway.healthcheck("embed_local")
    assert result["ready"] is ready and result["want"] == requested
    assert calls == [("http://127.0.0.1:11434/api/tags", "GET", None)]
    assert ("message" in result) is (not ready)
