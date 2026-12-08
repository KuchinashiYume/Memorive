import json
from io import BytesIO
from types import SimpleNamespace

from memorive.models.validation import embeddings
from memorive.models.validation.runner import LiveModelValidationRunner


def test_local_embedding_receipt_counts_input_without_generated_tokens(tmp_path, monkeypatch):
    model = "vector-model:latest"
    digest = "A" * 64
    counts = {"alpha": 3, "beta": 5}

    def respond(request, *, timeout):
        if request.get_method() == "GET":
            body = {"models": [{"model": model, "digest": digest}]}
        else:
            value, = json.loads(request.data)["input"]
            body = {"model": model, "embeddings": [[0.5, 1.0]], "prompt_eval_count": counts[value]}
        return BytesIO(json.dumps(body).encode())

    monkeypatch.setattr(embeddings, "build_opener", lambda *handlers: SimpleNamespace(open=respond))
    runner = LiveModelValidationRunner(credential_resolver=lambda ref: None,
        preferences_loader=lambda: {"proxy_mode": "NONE", "proxy_address": "", "request_timeout_seconds": 30},
        scratch_root=tmp_path)
    service = {"model_name": model, "model_digest": digest, "chat_endpoint": "http://localhost:11434/api/chat",
               "endpoint_kind": "ollama", "execution_eligible": True, "exact_identity_available": True}
    result = runner.execute_embeddings(profile_kind="LOCAL", service=service, model=service,
        inputs=list(counts), purpose="research_retrieval", timeout_seconds=30)
    assert result["status"] == "PASS"
    assert result["execution_receipt"]["token_usage"] == {"prompt_tokens": 8, "completion_tokens": 0}

