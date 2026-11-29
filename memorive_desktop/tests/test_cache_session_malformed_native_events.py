"""A native event that the continuation cannot use must leave a failed completion receipt."""
import json
from pathlib import Path

import pytest

from memorive.models.gateway.cache_session import REVISION
from memorive.models.validation.runner import LiveModelValidationRunner
from memorive.models.validation.transport import ProcessResult
from tests.test_cli_structured_chat import SCHEMA, Tool, codex_events


@pytest.mark.parametrize("bad", ["scalar", "list", "thread-array", "thread-object", "thread-number", "mixed-thread"])
def test_malformed_session_cannot_escape_receipt_or_resume(tmp_path, bad):
    thread = "11111111-1111-4111-8111-111111111111"
    good = codex_events(json.dumps({"payload": {"value": "fine"}}))
    events = [json.loads(line) for line in good.splitlines()]
    if bad in ("scalar", "list"):
        events.insert(1, None if bad == "scalar" else [])
    elif bad == "mixed-thread":
        events.insert(1, {"type": "thread.started", "thread_id": ["malformed"]})
    else:
        events[0]["thread_id"] = {"thread-array": [thread], "thread-object": {"id": thread}, "thread-number": 17}[bad]
    output = b"\n".join(json.dumps(event).encode() for event in events)
    executable = tmp_path / "synthetic.exe"
    executable.write_bytes(b"fixture")
    tool = Tool(ProcessResult(True, 0, output, b""))
    runner = LiveModelValidationRunner(credential_resolver=lambda _ref: b"unused",
        preferences_loader=lambda: {"proxy_mode": "NONE", "proxy_address": "", "request_timeout_seconds": 30},
        scratch_root=tmp_path, process_transport=tool, executable_resolver=lambda _value: str(executable))
    params = dict(profile_kind="CLI", service={"adapter_id": "codex_cli", "executable": "fake"},
        model={"model_name": "gpt-5.6-sol", "prompt_cache_session": REVISION, "prompt_cache_scope": "test",
               "prompt_cache_transport_schema": {"type": "object", "properties": {"payload": SCHEMA},
               "required": ["payload"], "additionalProperties": False}},
        prompt="<SOURCE_CONTEXT>\nsource\n</SOURCE_CONTEXT>\nstep", response_schema=SCHEMA, purpose="research_chat")
    reply = runner.execute_structured_chat(**params)
    assert (reply["status"], reply["reason"], reply["external_model_calls"], reply["external_process_launches"]) == (
        "FAILED", "CODEX_CONTINUATION_VALIDATION_FAILED", 1, 1)
    lane = Path(tool.calls[0]["cwd"])
    failed = json.loads((lane / "session-call-000001.complete.json").read_bytes())
    assert failed["status"] == "FAILED"
    tool.result = ProcessResult(True, 0, good, b"")
    retried = runner.execute_structured_chat(**params)
    assert (retried["status"], retried["response"], len(tool.calls)) == ("PASS", {"value": "fine"}, 2)
    assert "resume" not in tool.calls[1]["argv"]
