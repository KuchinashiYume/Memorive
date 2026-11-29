import json

import pytest

from modules.model_gateway.test_local_structured_chat import binding, fake_transport
from memorive.models.gateway.local_structured_chat import LocalStructuredChatAdapter, _canonical_sha256


@pytest.mark.parametrize("phase", ["none", "version", "chat"])
@pytest.mark.parametrize("answer", ["first", "second"])
def test_local_post_and_receipt_keep_requested_schema(phase, answer):
    schema = {"properties": {"answer": {"const": "first"}}}
    expected_hash = _canonical_sha256(schema)
    transport, calls, posts = fake_transport(content=json.dumps({"answer": answer}))

    def change_during_transport(request, *, timeout):
        if request.full_url.endswith("/" + phase):
            schema["properties"]["answer"]["const"] = "second"
        return transport(request, timeout=timeout)

    outcome = LocalStructuredChatAdapter(urlopen=change_during_transport).execute(
        prompt="local synthetic record", schema=schema, binding=binding(), purpose="sample")
    observed = (posts[0]["format"]["properties"]["answer"]["const"],
                outcome.request_projection["schema_sha256"], outcome.success, outcome.error_code)
    assert observed == ("first", expected_hash, answer == "first",
                        None if answer == "first" else "MODEL_CONTENT_SCHEMA_INVALID"), "dispatched schema"
    assert len(calls) == 3 and outcome.receipt["local_model_request_count"] == 1
