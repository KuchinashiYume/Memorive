"""Transport and protocol decoding must use the same frozen maximum response size."""
import hashlib
import io
import json
from types import SimpleNamespace
import pytest
from memorive.models.gateway.model_api_relay import RelayContractError, SafeRelayClient
from tests.modules.model_gateway.test_model_api_relay import NOW, catalog_for, manifest


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("permitted", [False, True])
def test_response_size_follows_protocol_manifest(stream, permitted):
    answer = "x" * (1024 * 1024)
    if stream:
        event = {"choices":[{"delta":{"content":answer},"finish_reason":"stop"}]}
        raw = ("data: " + json.dumps(event) + "\n\ndata: [DONE]\n\n").encode()
    else:
        raw = json.dumps({"choices":[{"message":{"content":answer},"finish_reason":"stop"}]}).encode()
    limit = len(raw) if permitted else len(raw)-1
    resolved = catalog_for(m=manifest(max_response_bytes=limit,streaming=stream)).resolve(
        "relay-openai-chat-v1",role="distill",capability="chat",at=NOW)
    opens = []
    def opener(request, timeout):
        opens.append(request.full_url)
        response = io.BytesIO(raw)
        response.status = 200
        response.headers = {"Content-Type":"text/event-stream" if stream else "application/json"}
        return response
    client = SafeRelayClient(opener=opener, environ={resolved.profile["credential_ref"]:"synthetic"},
                             resolver=lambda *_a, **_k: [(2,1,6,"",("8.8.8.8",443))])
    def receive():
        return client.invoke(resolved,SimpleNamespace(task_type="distill"),{"messages":[{"role":"user","content":"fixture"}]})
    if permitted:
        result = receive()
        assert result["text"] == answer
        assert result["response_body_hash"] == hashlib.sha256(raw).hexdigest().upper()
    else:
        with pytest.raises(RelayContractError, match="^RESPONSE_OVERSIZE$"):
            receive()
    assert len(opens) == 1 and "max_response_bytes" not in resolved.profile
