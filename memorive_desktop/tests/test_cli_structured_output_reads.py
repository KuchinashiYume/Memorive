"""Capture the CLI reply once per dispatched command, including its failure paths."""
import json
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

from memorive.models.calls import ledger
from memorive.models.validation import runner
from memorive.models.validation.transport import ProcessResult
from tests.test_cli_structured_chat import ANSWER, SCHEMA, Tool, claude_stream, codex_events


@pytest.mark.parametrize("adapter, model, process, status", [
    ("codex_cli", "gpt-5.6-sol", ProcessResult(True, 0, codex_events(ANSWER), b""), "PASS"),
    ("claude_code", "claude-haiku-5-5", ProcessResult(True, 0, claude_stream(ANSWER), b""), "PASS"),
    ("claude_code", "claude-haiku-5-5", ProcessResult(True, 0, claude_stream("{}"), b""), "FAILED"),
    ("codex_cli", "gpt-5.6-sol", ProcessResult(True, 0, b"", b""), "FAILED"),
    ("codex_cli", "gpt-5.6-sol", ProcessResult(True, 0, codex_events(ANSWER, model="different"), b""), "FAILED"),
    ("codex_cli", "gpt-5.6-sol", ProcessResult(True, None, b"", b"", timed_out=True), "FAILED"),
    ("claude_code", "claude-haiku-5-5", ProcessResult(False, None, b"", b""), "FAILED"),
    ("codex_cli", "gpt-5.6-sol", ProcessResult(True, 0, b"{", b"", output_truncated=True), "FAILED"),
])
def test_cli_output_is_extracted_once(tmp_path, monkeypatch, record_property, adapter, model, process, status):
    original = runner._structured_document_from_output
    parsed = []

    def parse(output):
        parsed.append(output)
        return original(output)

    schemas = []

    class SchemaRecordingTool(Tool):
        def run(self, **kwargs):
            argv = kwargs["argv"]
            if "--output-schema" in argv:
                schemas.append(Path(argv[argv.index("--output-schema") + 1]).read_bytes().hex())
            return super().run(**kwargs)

    monkeypatch.setattr(runner, "time", SimpleNamespace(monotonic=lambda: 100))
    monkeypatch.setattr(runner, "_structured_document_from_output", parse)
    fixed_ids = iter(["1" * 32, "2" * 32])
    monkeypatch.setattr(ledger, "uuid4", lambda: SimpleNamespace(hex=next(fixed_ids)))
    monkeypatch.setattr(ledger, "now", lambda: "2026-01-01T00:00:00+00:00")
    monkeypatch.setattr(ledger, "time", SimpleNamespace(monotonic=lambda: 100))
    monkeypatch.chdir(tmp_path)
    workspace = Path("synthetic-workspace")
    workspace.mkdir()
    monkeypatch.setattr(runner, "structured_chat_workspace", lambda *args, **kwargs: nullcontext(workspace))
    executable = Path("synthetic.exe")
    executable.write_bytes(b"fixture")
    tool = SchemaRecordingTool(process)
    client = runner.LiveModelValidationRunner(
        credential_resolver=lambda _ref: b"unused",
        preferences_loader=lambda: {"proxy_mode": "NONE", "proxy_address": "", "request_timeout_seconds": 30},
        scratch_root=tmp_path, process_transport=tool, executable_resolver=lambda _value: str(executable))
    reply = client.execute_structured_chat(profile_kind="CLI", service={"adapter_id": adapter, "executable": adapter},
        model={"model_name": model, "max_output_tokens_mode": "PROVIDER_DEFAULT"}, prompt="空の値",
        response_schema=SCHEMA, purpose="research_chat")
    ledger_files = {path.relative_to(tmp_path).as_posix(): path.read_bytes().hex()
                    for path in sorted((tmp_path / "model_call_ledger").rglob("*.json"))}
    record_property("observations", json.dumps({"reply": reply, "schemas": schemas, "ledger": ledger_files,
        "stdin": [call["stdin_bytes"].hex() for call in tool.calls], "launches": len(tool.calls)},
        sort_keys=True, ensure_ascii=True))
    record_property("parse_calls", len(parsed))
    assert reply["status"] == status
    assert parsed == [process.stdout]
