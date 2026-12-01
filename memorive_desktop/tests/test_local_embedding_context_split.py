import hashlib
import json
import math
from io import BytesIO
from types import SimpleNamespace
from urllib.error import HTTPError

import pytest

from memorive.models.validation import embeddings
from memorive.models.validation.runner import LiveModelValidationRunner


@pytest.mark.parametrize("status", [400, 413])
@pytest.mark.parametrize("message", [
    "the input length exceeds the context length of the model",
    "input length exceeds maximum context length",
])
def test_local_embedding_recognizes_context_limit(status, message):
    diagnostic = embeddings._local_embedding_http_diagnostic(status, json.dumps({"error": message}).encode())
    assert diagnostic["classification"] == "INPUT_CONTEXT_EXCEEDED"
    assert diagnostic["context_length_marker"] is True


def test_local_embedding_preserves_unrelated_payload_failure():
    diagnostic = embeddings._local_embedding_http_diagnostic(413, b'{"error":"request body too large"}')
    assert diagnostic["classification"] == "HTTP_FAILURE"
    assert diagnostic["context_length_marker"] is False


@pytest.mark.parametrize("status", [400, 413])
def test_local_embedding_aggregates_split_in_original_input_slot(status, tmp_path, monkeypatch):
    model = "test-vector:latest"
    digest = "A" * 64
    left, right = "a" * 30, "b" * 20
    original = left + " " + right
    vectors = {left: [1, 0], right: [0, 1], "short": [0, -1]}
    requests = []

    def respond(request, *, timeout):
        if request.get_method() == "GET":
            body = {"models": [{"name": model, "model": model, "digest": digest}]}
        else:
            payload = json.loads(request.data)
            value, = payload["input"]
            requests.append(payload)
            if value == original:
                raise HTTPError(request.full_url, status, "size limit", {},
                                BytesIO(b'{"error":"input length exceeds the context length"}'))
            body = {"model": model, "embeddings": [vectors[value]]}
        return BytesIO(json.dumps(body).encode())

    monkeypatch.setattr(embeddings, "build_opener", lambda *handlers: SimpleNamespace(open=respond))
    runner = LiveModelValidationRunner(
        credential_resolver=lambda ref: None,
        preferences_loader=lambda: {"proxy_mode": "NONE", "proxy_address": "", "request_timeout_seconds": 30},
        scratch_root=tmp_path,
    )
    service = {"model_name": model, "model_digest": digest, "chat_endpoint": "http://localhost:11434/api/chat",
               "endpoint_kind": "ollama", "execution_eligible": True, "exact_identity_available": True}
    result = runner.execute_embeddings(profile_kind="LOCAL", service=service, model=service,
                                       inputs=[original, "short"], purpose="research_retrieval", timeout_seconds=30)
    assert result["status"] == "PASS"
    assert requests == [{"model": model, "input": [text], "truncate": False}
                        for text in (original, left, right, "short")]
    combined, neighbor = result["vectors"]
    assert combined == pytest.approx([3 / math.sqrt(13), 2 / math.sqrt(13)])
    assert neighbor == [0, -1]
    split = result["execution_receipt"]["adaptive_embedding_split"]
    assert split["split_event_count"] == 1
    event, = split["events"]
    assert event["trigger"]["http_status"] == status
    assert event["original_sha256"] == hashlib.sha256(original.encode()).hexdigest().upper()
    assert event["child_chars"] == [len(left), len(right)]
    assert event["source_chunk_identity_preserved"] is True
