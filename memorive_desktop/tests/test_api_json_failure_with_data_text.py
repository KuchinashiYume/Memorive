"""The literal letters data: in provider JSON cannot change how the failure receipt is read."""
import json
import pytest
from test_structured_chat_failures import _FailingHttp, _call_profile


@pytest.mark.parametrize("marker", ["data: marker", "plain marker"])
def test_json_rejection_remains_a_model_lookup_failure(tmp_path, marker):
    http = _FailingHttp(404,json.dumps({"error":{"code":"model_not_found","message":marker}}).encode())
    result = _call_profile(tmp_path,http,{"api_protocol":"OPENAI_COMPATIBLE"})
    assert result["reason"] == "API_MODEL_NOT_AVAILABLE"
    diagnostic = result["execution_receipt"]["transport_diagnostic"]
    assert diagnostic["provider_body_json"] is True
    assert diagnostic["provider_error_code"] == "model_not_found" and len(http.calls) == 1


@pytest.mark.parametrize("marker", ["metadata: missing output", "missing output"])
def test_invalid_json_answer_keeps_reported_paid_usage(tmp_path, marker):
    body = {"model":"test-model","choices":[{"message":{"content":marker},"finish_reason":"stop"}],
            "usage":{"prompt_tokens":17,"completion_tokens":4}}
    http = _FailingHttp(200,json.dumps(body).encode())
    result = _call_profile(tmp_path,http,{"api_protocol":"OPENAI_COMPATIBLE"})
    assert result["status"] == "FAILED" and result["reason"] == "STRUCTURED_CHAT_RESPONSE_INVALID"
    receipt = result["execution_receipt"]
    assert receipt["transport_diagnostic"]["provider_body_json"] is True
    assert receipt["returned_model"] == "test-model"
    assert receipt["token_usage"]["prompt_tokens"] == 17 and receipt["token_usage"]["completion_tokens"] == 4
    assert len(http.calls) == 1
