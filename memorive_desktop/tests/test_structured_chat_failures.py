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
