import hashlib
import io
import json

import pytest

from memorive.models.gateway import local_structured_chat
from memorive.models.validation.runner import LiveModelValidationRunner
from memorive.models.validation.structured import _structured_prompt


@pytest.mark.parametrize("native", [True, False])
@pytest.mark.parametrize("prompt", ["Short text", "Return exactly one JSON object.\n这是用户自己的原文。\n"])
def test_actual_prompt_matches_behavior_receipt(native, prompt, tmp_path, monkeypatch):
    requested = "model-test"
    digest = "A" * 64
    captured = []
    schema = {"type": "object", "properties": {"answer": {"type": "string", "description": "frozen schema marker"}}}
    def send(req, *, timeout):
        if req.full_url.endswith("/tags"):
            out = {"models": [{"model":requested, "digest":digest}]}
        elif req.full_url.endswith("/version"):
            out = {"version": "1"}
        else:
            captured.append(json.loads(req.data)["messages"][-1]["content"].encode())
            content = {"content": '{"answer":"ok"}'}
            out = ({"model": requested, "message":content, "prompt_eval_count":1, "eval_count":1} if native
                   else {"model": requested, "choices":[{"message":content,"finish_reason":"stop"}],
                         "usage":{"prompt_tokens":1,"completion_tokens":1}})
        return io.BytesIO(json.dumps(out).encode())
    monkeypatch.setattr(local_structured_chat, "_default_open", send)
    service = dict(endpoint_kind="ollama" if native else "openai_compatible",
                   chat_endpoint="http://127.0.0.1:8000" + ("/api/chat" if native else "/v1/chat/completions"),
                   execution_eligible=True, exact_identity_available=True, model_digest=digest if native else None,
                   structured_chat_adapter="EvaluationAssets_LOCAL_STRUCTURED_CHAT_V1" if native else "LOCAL_OPENAI_COMPATIBLE_CHAT_V1")
    runner = LiveModelValidationRunner(credential_resolver=lambda ref: b"", preferences_loader=lambda: {}, scratch_root=tmp_path)
    result = runner.execute_structured_chat(profile_kind="LOCAL", service=service, model={"model_name":requested}, prompt=prompt,
                                            response_schema=schema, purpose="research_chat")
    assert result["status"] == "PASS" and len(captured) == result["external_model_calls"] == 1
    assert captured[0] == _structured_prompt(prompt, schema), "wire prompt repeated"
    assert hashlib.sha256(captured[0]).hexdigest().upper() == result["execution_receipt"]["behavior_sha256"]
