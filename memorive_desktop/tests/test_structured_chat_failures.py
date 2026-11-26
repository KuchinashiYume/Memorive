"""A structured chat request that fails, on each route: API, command-line tool, local model.

LiveModelValidationRunner.execute_structured_chat sends every model request of the app; a route
(_send_api, _send_cli, _send_local) that cannot get a reply returns _ChatAttempt.failed(...). These
tests run each route against a stand-in transport that fails and check the failed result: status,
reason, and the receipt with the route, the returned model, the transport diagnostic and the call
counts that the route passed to failed(). Nothing leaves the computer.
"""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
from urllib.error import HTTPError, URLError

import pytest

from memorive.models.validation.transport import HttpResponse, ProcessResult
from memorive.models.validation.runner import LiveModelValidationRunner

SCHEMA = {"type": "object", "required": ["ok"], "properties": {"ok": {"type": "boolean"}}}
PREFERENCES = {"proxy_mode": "NONE", "proxy_address": "", "request_timeout_seconds": 30}


class _FailingHttp:
    def __init__(self, status=500, body=b'{"error": {"message": "server error"}}'):
        self.calls = []
        self.status, self.body = status, body

    def request(self, **request):
        self.calls.append(request)
        return HttpResponse(status_code=self.status, body=self.body)


class _FailingProcess:
    def __init__(self):
        self.calls = []

    def run(self, **request):
        self.calls.append(request)
        return ProcessResult(True, 1, b"", b"the tool stopped", duration_ms=5)


def _check_failed(result, requested_model, *, route, counts):
    """counts: external_network_calls, provider_calls, external_model_calls, external_process_launches."""
    assert result["status"] == "FAILED"
    assert isinstance(result["reason"], str) and result["reason"]
    receipt = result["execution_receipt"]
    assert receipt["status"] == "FAILED" and receipt["failure_reason"] == result["reason"]
    assert result["requested_model"] == receipt["requested_model"] == requested_model
    assert receipt["route"] == route
    names = ("external_network_calls", "provider_calls", "external_model_calls", "external_process_launches")
    assert tuple(result[name] for name in names) == counts
    return receipt


def _api_runner(tmp_path, http):
    return LiveModelValidationRunner(credential_resolver=lambda _ref: b"fixture-secret",
                                     preferences_loader=lambda: dict(PREFERENCES),
                                     scratch_root=tmp_path / "chat", http_transport=http)


def _ask_api(runner):
    return runner.execute_structured_chat(
        profile_kind="API", service={"provider": "ANTHROPIC_API_KEY_00", "credential_ref": "REF:fixture"},
        model={"model_name": "claude-opus-5", "max_output_tokens_mode": "EXPLICIT"},
        prompt="Return one object.", response_schema=SCHEMA, purpose="research_chat")


def _call_profile(tmp_path, http, service, name="test-model"):
    return _api_runner(tmp_path, http).execute_structured_chat(
        profile_kind="API", service={"provider":"relay", "api_base_url":"https://relay.example/v1",
                                    "credential_ref":"REF:test", **service},
        model={"model_name":name,"max_output_tokens_mode":"EXPLICIT"}, prompt="Return one object.",
        response_schema=SCHEMA, purpose="research_chat", max_output_tokens=32)


def test_responses_through_live_runner_returns_only_final_text_and_usage(tmp_path):
    payload = {"model":"test-model","status":"completed","usage":{"input_tokens":8,"output_tokens":4},
               "output":[{"type":"reasoning","summary":[]},{"type":"message","content":[
                   {"type":"output_text","text":'{"ok":true}'}]}]}
    http = _FailingHttp(200, json.dumps(payload).encode())
    result = _call_profile(tmp_path, http, {"api_protocol":"OPENAI_RESPONSES",
        "api_reasoning":{"mode":"effort","value":"future-high"}, "user_max_output_tokens":16})
    assert result["status"] == "PASS" and result["response"] == {"ok":True}
    request, = http.calls
    assert request["url"] == "https://relay.example/v1/responses"
    wire = json.loads(request["body"])
    assert wire["max_output_tokens"] == 16 and wire["reasoning"] == {"effort":"future-high"}
    assert "reasoning_effort" not in wire and wire["store"] is False
    receipt = result["execution_receipt"]
    assert receipt["transport_diagnostic"]["reasoning_effort"] == "future-high"
    assert receipt["token_usage"]["completion_tokens"] == 4


@pytest.mark.parametrize("error_field", ["type","code"])
def test_relay_model_not_found_preserves_connectivity_and_never_retries(tmp_path, error_field):
    http = _FailingHttp(404, json.dumps({"error":{error_field:"model_not_found","message":"private detail"}}).encode())
    result = _call_profile(tmp_path, http, {"api_protocol":"ANTHROPIC", "api_auth_mode":"BEARER",
                                          "api_reasoning":{"mode":"default"}})
    assert result["reason"] == "API_MODEL_NOT_AVAILABLE" and len(http.calls) == 1
    assert "private detail" not in json.dumps(result)
    assert result["execution_receipt"]["transport_diagnostic"]["http_status"] == 404


def test_native_body_pointer_and_output_cap_through_runner(tmp_path):
    http = _FailingHttp(200, b'{"model":"test-model","usage":{"prompt_tokens":3,"completion_tokens":4},"reply":[{"text":"{\\"ok\\":true}"}]}')
    template = {"body":{"model":"{{model}}","turns":"{{messages}}","shape":"{{schema}}","vendor":{"new":False},
                        "max_tokens":999}, "text_pointer":"/reply/0/text"}
    result = _call_profile(tmp_path,http,{"api_protocol":"OPENAI_COMPATIBLE","api_request_template":template})
    assert result["status"] == "PASS" and result["response"] == {"ok":True}
    wire = json.loads(http.calls[0]["body"])
    assert wire["model"] == "test-model" and wire["max_tokens"] == 32 and wire["shape"] == SCHEMA
    assert wire["vendor"] == {"new":False} and "Return one object" in wire["turns"][0]["content"]


def test_messages_auth_header_refs_are_resolved_at_dispatch_only(tmp_path):
    class CapturingHttp(_FailingHttp):
        def request(self, **req):
            self.headers = dict(req["headers"])
            return super().request(**req)
    http = CapturingHttp(404, b'{"error":{"type":"model_not_found"}}')
    result = _call_profile(tmp_path,http,{"api_protocol":"ANTHROPIC","api_auth_mode":"BEARER",
        "api_header_refs":{"x-tenant-key":"REF:aux"}, "api_reasoning":{"mode":"default"}})
    assert http.headers["Authorization"] == "Bearer fixture-secret" and http.headers["x-tenant-key"] == "fixture-secret"
    assert "x-api-key" not in http.headers and "fixture-secret" not in json.dumps(result)


def test_smaller_native_limit_is_reported_verbatim(tmp_path):
    http = _FailingHttp(404, b'{"error":{"type":"model_not_found"}}')
    result = _call_profile(tmp_path,http,{"api_protocol":"ANTHROPIC","api_request_template":{"body":{"max_tokens":8}}})
    assert json.loads(http.calls[0]["body"]) == {"max_tokens":8,"model":"test-model"}
    receipt = result["execution_receipt"]
    assert receipt["output_budget"]["effective_sent_tokens"] == receipt["transport_diagnostic"]["request_max_output_tokens"] == 8


def test_incomplete_responses_preserves_only_visible_text(tmp_path):
    response = {"model":"test-model","status":"incomplete","incomplete_details":{"reason":"max_output_tokens"},
                "output":[{"type":"reasoning","content":[{"type":"output_text","text":"internal"}]},
                          {"type":"message","content":[{"type":"output_text","text":"partial"}]}]}
    result = _call_profile(tmp_path, _FailingHttp(200,json.dumps(response).encode()), {"api_protocol":"OPENAI_RESPONSES"})
    assert result["reason"] == "STRUCTURED_CHAT_JSON_TRUNCATED"
    evidence = result["execution_receipt"]["transport_diagnostic"]
    assert Path(evidence["visible_response_path"]).read_text() == "partial"


@pytest.mark.parametrize("body,reason", [
    ({"max_tokens":10, "max_output_tokens":20},"API_OUTPUT_LIMIT_AMBIGUOUS"),
    ({"model":"another-model"},"API_REQUEST_TEMPLATE_MODEL_MISMATCH")])
def test_ambiguous_native_request_fails_before_sending(tmp_path,body,reason):
    http = _FailingHttp()
    with pytest.raises(ValueError, match=reason):
        _call_profile(tmp_path,http,{"api_protocol":"OPENAI_COMPATIBLE","api_request_template":{"body":body}})
    assert not http.calls


def test_responses_sse_requires_terminal_even_with_valid_json_delta():
    from memorive.models.validation.transport import _read_chat_stream, _ResponseInterrupted
    from memorive.models.validation.api_route import _api_chat_response
    from memorive.models.endpoints import _api_profile
    class Stream(io.BytesIO):
        status = 200
    def event(kind, **data):
        return b'data: '+json.dumps({"type":kind,**data}).encode()+b'\n\n'
    url = "https://relay.example/v1/responses"
    profile = _api_profile({"provider":"test","api_base_url":"https://relay.example/v1","api_protocol":"OPENAI_RESPONSES"})
    delta = event("response.output_text.delta",delta='{"ok":true}')
    with pytest.raises(_ResponseInterrupted):
        _read_chat_stream(Stream(delta), b'{}', url)
    terminal = {"status":"completed","model":"test-model","output":[{"type":"message","content":[
        {"type":"output_text","text":'{"ok":true}'}]}],"usage":{"input_tokens":3,"output_tokens":4}}
    completed = _read_chat_stream(Stream(delta+event("response.completed",response=terminal)), b'{}', url)
    assert _api_chat_response(profile,completed.body) == ("test-model",{"ok":True},terminal["usage"])
    terminal.update(status="incomplete",incomplete_details={"reason":"max_output_tokens"})
    short = _read_chat_stream(Stream(event("response.incomplete",response=terminal)), b'{}', url)
    with pytest.raises(ValueError,match="JSON_TRUNCATED"):
        _api_chat_response(profile,short.body)


def test_light_subtasks_respect_always_on_and_unknown_defaults():
    from memorive.models.execution.runs import least_thinking
    for service, model, expected in [
        ({"provider":"Claude"},"claude-opus-5-5",{"mode":"effort","value":"low"}),
        ({"provider":"Qwen"},"qwen-flash",{"mode":"off"}),
        ({"provider":"relay","api_protocol":"ANTHROPIC","api_base_url":"https://relay.example/v1"},"future",{"mode":"default"}),
    ]:
        result = least_thinking("API",service,{"model_name":model,"api_reasoning":{"mode":"effort","value":"high"}})
        assert result["api_reasoning"] == expected
    # A model saved before api_reasoning, unknown to the registry, keeps its old lowering: thinking off where it can be off.
    from memorive.models.endpoints import _api_profile
    from memorive.models.validation.api_route import _api_chat_request
    service = {"provider":"Qwen","api_protocol":"OPENAI_COMPATIBLE","api_base_url":"https://dashscope.aliyuncs.com/compatible-mode/v1"}
    light = least_thinking("API",service,{"model_name":"qwen3.8-27b","thinking":True,"reasoning_effort":"high"})
    assert light == {"model_name":"qwen3.8-27b","tier":"economy","thinking":False}
    body = json.loads(_api_chat_request(_api_profile(service), model="qwen3.8-27b", prompt="{}", response_schema={"type": "object"},
                                        max_output_tokens=24, model_config=light))
    assert body["enable_thinking"] is False


def test_an_api_request_answered_with_a_server_error_fails(tmp_path):
    http = _FailingHttp()
    result = _ask_api(_api_runner(tmp_path, http))
    receipt = _check_failed(result, "claude-opus-5", route="EXISTING_SETTINGS_API_TRANSPORT", counts=(1, 1, 1, 0))
    assert receipt["returned_model"] is None
    assert receipt["transport_diagnostic"]["http_status"] == 500
    assert len(http.calls) == 1


def test_an_api_reply_without_content_fails_and_keeps_the_returned_model(tmp_path):
    body = json.dumps({"id": "m", "model": "claude-opus-5", "content": [], "stop_reason": "end_turn",
                       "usage": {"input_tokens": 3, "output_tokens": 0}}).encode()
    result = _ask_api(_api_runner(tmp_path, _FailingHttp(200, body)))
    receipt = _check_failed(result, "claude-opus-5", route="EXISTING_SETTINGS_API_TRANSPORT", counts=(1, 1, 1, 0))
    assert result["reason"] == "STRUCTURED_CHAT_RESPONSE_EMPTY"
    assert receipt["returned_model"] == "claude-opus-5"


def test_a_command_line_tool_that_exits_with_an_error_fails(tmp_path):
    executable = tmp_path / "codex.exe"
    executable.write_bytes(b"codex-cli-fixture")
    process = _FailingProcess()
    runner = LiveModelValidationRunner(credential_resolver=lambda _ref: b"unused",
                                       preferences_loader=lambda: dict(PREFERENCES),
                                       scratch_root=tmp_path / "chat", process_transport=process,
                                       executable_resolver=lambda _value: str(executable.resolve()))
    result = runner.execute_structured_chat(
        profile_kind="CLI",
        service={"adapter_id": "codex_cli", "executable": "codex",
                 "cli_binary_sha256": hashlib.sha256(executable.read_bytes()).hexdigest().upper()},
        model={"model_name": "gpt-5.6-luna", "thinking_mode": "high", "max_output_tokens_mode": "PROVIDER_DEFAULT"},
        prompt="Return one object.", response_schema=SCHEMA, purpose="research_chat")
    receipt = _check_failed(result, "gpt-5.6-luna", route="CODEX_CLI_SUBSCRIPTION", counts=(0, 0, 1, 1))
    assert (receipt["region"], receipt["egress"]) == ("OPENAI_MANAGED_UNDISCLOSED", "CODEX_CLI")
    assert receipt["transport_diagnostic"]["returncode"] == 1
    assert len(process.calls) == 1


def test_another_command_line_tool_names_itself_in_the_receipt(tmp_path):
    executable = tmp_path / "claude.exe"
    executable.write_bytes(b"claude-code-fixture")
    process = _FailingProcess()
    runner = LiveModelValidationRunner(credential_resolver=lambda _ref: b"unused",
                                       preferences_loader=lambda: dict(PREFERENCES),
                                       scratch_root=tmp_path / "chat", process_transport=process,
                                       executable_resolver=lambda _value: str(executable.resolve()))
    result = runner.execute_structured_chat(
        profile_kind="CLI", service={"adapter_id": "claude_code", "executable": "claude"},
        model={"model_name": "claude-haiku-5-5", "max_output_tokens_mode": "PROVIDER_DEFAULT"},
        prompt="Return one object.", response_schema=SCHEMA, purpose="research_chat")
    receipt = _check_failed(result, "claude-haiku-5-5", route="CLAUDE_CODE_SUBSCRIPTION", counts=(0, 0, 1, 1))
    assert (receipt["region"], receipt["egress"]) == ("PROVIDER_MANAGED_UNDISCLOSED", "CLAUDE_CODE")
    assert len(process.calls) == 1


def test_a_local_model_that_cannot_be_reached_fails(tmp_path, monkeypatch):
    import memorive.models.gateway.local_structured_chat as local_chat

    def unreachable(*_args, **_kwargs):
        raise URLError("connection refused")

    monkeypatch.setattr(local_chat, "_default_open", unreachable)
    runner = LiveModelValidationRunner(credential_resolver=lambda _ref: b"unused",
                                       preferences_loader=lambda: dict(PREFERENCES),
                                       scratch_root=tmp_path / "chat")
    result = runner.execute_structured_chat(
        profile_kind="LOCAL",
        service={"endpoint_kind": "ollama", "structured_chat_adapter": "EvaluationAssets_LOCAL_STRUCTURED_CHAT_V1",
                 "execution_eligible": True, "exact_identity_available": True,
                 "chat_endpoint": "http://127.0.0.1:11434/api/chat", "model_digest": "A" * 64},
        model={"model_name": "qwen3:8b", "max_output_tokens_mode": "PROVIDER_DEFAULT"},
        prompt="Return one object.", response_schema=SCHEMA, purpose="research_chat")
    receipt = _check_failed(result, "qwen3:8b", route="OLLAMA_LOOPBACK", counts=(0, 0, 0, 0))
    assert {"local_model_request_count", "local_receipt_sha256"} <= set(receipt["transport_diagnostic"])


@pytest.mark.parametrize("whole", [False, True])
def test_a_local_model_is_to_refuse_a_request_it_cannot_read_whole_only_where_asked(tmp_path, monkeypatch, whole):
    """Ollama leaves out half of a request longer than its context, unless the request says it is not to."""
    import memorive.models.gateway.local_structured_chat as local_chat
    asked = []

    def ollama(request, **_kwargs):
        if request.get_method() == "GET":
            return io.BytesIO(json.dumps({"models": [{"model": "qwen3:8b", "digest": "a" * 64}], "version": "0.40.17"}).encode())
        asked.append(json.loads(request.data))
        if asked[-1].get("truncate") is False:
            raise HTTPError(request.full_url, 400, "Bad Request", {}, io.BytesIO(
                b'{"error":"request (10001 tokens) exceeds the available context size (8192 tokens), try increasing it"}'))
        return io.BytesIO(json.dumps({"model": "qwen3:8b", "message": {"content": '{"ok": true}'}, "done_reason": "stop",
                                      "prompt_eval_count": 4099, "eval_count": 5}).encode())

    monkeypatch.setattr(local_chat, "_default_open", ollama)
    runner = LiveModelValidationRunner(credential_resolver=lambda _ref: b"unused",
                                       preferences_loader=lambda: dict(PREFERENCES),
                                       scratch_root=tmp_path / "chat")
    result = runner.execute_structured_chat(
        profile_kind="LOCAL",
        service={"endpoint_kind": "ollama", "structured_chat_adapter": "EvaluationAssets_LOCAL_STRUCTURED_CHAT_V1",
                 "execution_eligible": True, "exact_identity_available": True,
                 "chat_endpoint": "http://127.0.0.1:11434/api/chat", "model_digest": "A" * 64},
        model={"model_name": "qwen3:8b", "max_output_tokens_mode": "PROVIDER_DEFAULT", "runtime_context_tokens": 28672,
               **({"whole_request_only": True} if whole else {})},
        prompt="Return one object.", response_schema=SCHEMA, purpose="core_document_processing")
    assert result["status"] == ("FAILED" if whole else "PASS"), result
    assert not whole or result["reason"] == "LOCAL_REQUEST_EXCEEDS_CONTEXT"
    assert [(body.get("truncate"), body["options"]["num_ctx"]) for body in asked] == [(False if whole else None, 28672)]
