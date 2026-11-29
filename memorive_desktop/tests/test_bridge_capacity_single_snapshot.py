"""Bind a structure call's budget receipt to the same registry version as the actual request."""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from memorive.documents.workflow.model_bridge import CoreModelBridge
from memorive.models.gateway import capabilities


@pytest.mark.parametrize("kind,mode,expected", [
    ("API", "automatic", 211),
    ("API", "explicit", 19),
    ("CLI", "automatic", None),
    ("LOCAL", "automatic", 211),
])
def test_budget_source_and_request_use_one_descriptor(tmp_path, monkeypatch, kind, mode, expected):
    name = "synthetic-budget-model"
    path = tmp_path / "registry.json"

    def encoded(limit):
        return json.dumps({"providers": {"synthetic": {name: {"max_output_tokens": limit}}}}).encode()

    first, later = encoded(211), encoded(73)
    path.write_bytes(first)
    replacement = tmp_path / "later.json"
    replacement.write_bytes(later)
    monkeypatch.setattr(capabilities, "DEFAULT_REGISTRY_PATH", path)
    reads = []
    original = Path.read_bytes

    def swap_after_read(file):
        data = original(file)
        if file == path:
            reads.append(data)
            if len(reads) == 1:
                replacement.replace(path)
        return data

    monkeypatch.setattr(Path, "read_bytes", swap_after_read)
    sent = []

    def local_runner(**request):
        sent.append(request)
        return {"status": "PASS", "response": {"value": 1}, "returned_model": name,
                "requested_model": name, "execution_receipt": {"route": "stand-in"}}

    node = {"enabled": True, "profile_kind": kind, "profile_ref": "stand-in",
            "execution_profile": {"model": {"model_name": name}, "service": {}}}
    bridge = CoreModelBridge(workflow_config={"nodes": {"03_CARD_DISTILL": node}},
                             validation_runner=SimpleNamespace(execute_structured_chat=local_runner),
                             evidence_root=tmp_path / "calls")
    payload = {"messages": [{"role": "user", "content": "synthetic card"}]}
    if mode == "explicit":
        payload["max_tokens"] = 19
    result = bridge.call("distill", payload)
    [request] = sent
    budget = result["execution_receipt"]["output_budget"]
    assert budget["source"].endswith(hashlib.sha256(first).hexdigest().upper())
    assert request["max_output_tokens"] == budget["effective_sent_tokens"] == expected
    assert reads == [first]
    saved = json.loads((tmp_path / "calls" / "call-000001.post.json").read_text(encoding="utf8"))
    assert saved["execution_receipt"]["output_budget"] == budget
    assert original(path) == later
