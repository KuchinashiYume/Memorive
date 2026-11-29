import io
import json

import pytest

from memorive.models.gateway import local_structured_chat
from memorive.models.validation.runner import LiveModelValidationRunner


@pytest.mark.parametrize("kind", ["openai_compatible", "llama_cpp", "ollama"])
def test_local_model_receipt_describes_observed_evidence(kind, monkeypatch, tmp_path):
    name, digest, root = "test-model", "A" * 64, "http://127.0.0.1:1234"
    native = kind == "ollama"
    paths = []
    def open_fake(request, *, timeout):
        paths.append(request.full_url.removeprefix(root))
        if paths[-1] == "/api/tags":
            reply = {"models": [{"name": name, "digest": digest}]}
        elif paths[-1] == "/api/version":
            reply = {"version": "synthetic"}
        elif native:
            reply = {"model": name, "message": {"content": '{"answer":"ok"}'}, "prompt_eval_count": 4, "eval_count": 2}
        else:
            reply = {"model": name, "choices": [{"message": {"content": '{"answer":"ok"}'}, "finish_reason":"stop"}],
                     "usage": {"prompt_tokens":4, "completion_tokens":2}}
        return io.BytesIO(json.dumps(reply).encode())
    monkeypatch.setattr(local_structured_chat, "_default_open", open_fake)
    service = dict(endpoint_kind=kind, chat_endpoint=root + ("/api/chat" if native else "/v1/chat/completions"),
                   execution_eligible=True, exact_identity_available=True, model_digest=digest if native else None,
                   structured_chat_adapter="EvaluationAssets_LOCAL_STRUCTURED_CHAT_V1" if native else "LOCAL_OPENAI_COMPATIBLE_CHAT_V1")
    runner = LiveModelValidationRunner(credential_resolver=lambda ref: b"", preferences_loader=lambda: {}, scratch_root=tmp_path)
    result = runner.execute_structured_chat(profile_kind="LOCAL", model={"model_name":name}, service=service,
        purpose="research_chat", prompt="Synthetic", response_schema={"type":"object"}, timeout_seconds=30)
    assert result["status"] == "PASS" and result["response"] == {"answer":"ok"}
    assert paths == (["/api/tags", "/api/version", "/api/chat"] if native else ["/v1/chat/completions"])
    expected = "OLLAMA_EXACT_NAME_DIGEST_AND_RESPONSE_MODEL" if native else "PROVIDER_RESPONSE_MODEL_FIELD"
    assert result["execution_receipt"]["model_identity_evidence"] == expected, "actual model identity evidence"
