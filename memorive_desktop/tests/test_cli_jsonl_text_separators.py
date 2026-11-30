"""JSONL records use physical newlines; answer strings can contain Unicode separators."""
import hashlib
import json
import pytest
from memorive.models.cli.templates import default_template, parse_output
from memorive.models.validation.cli_route import _execution_codex_event_diagnostic


@pytest.mark.parametrize("mode", ["codex", "template"])
@pytest.mark.parametrize("separator,ending", [("\u0085","\n"),("\u2028","\r\n"),("\u2029","\r"),(" ","\r")])
def test_jsonl_preserves_answer_characters(mode, separator, ending):
    text = "First" + separator + "第二段"
    if mode == "codex":
        rows = [{"type":"item.completed","item":{"type":"agent_message","text":text}},
                {"type":"turn.completed","usage":{"input_tokens":2,"output_tokens":1}}]
    else:
        rows = [{"type":"final","text":text},{"type":"done","usage":{"total":3}}]
    stdout = ending.join(json.dumps(v, ensure_ascii=False) for v in rows).encode("utf-8")
    if mode == "codex":
        summary, error = _execution_codex_event_diagnostic(stdout, "example")
        assert error is None
        assert summary["event_count"] == 2 and summary["token_usage"]["total_tokens"] == 3
        assert summary["events_sha256"] == hashlib.sha256(stdout).hexdigest().upper()
    else:
        template = dict(default_template(), output={"mode":"jsonl", "events":[
            {"match":{"type":"final"},"operation":"replace","path":"text"}]},
            termination={"success":[{"type":"done"}],"failure":[]},
            metadata={"usage_paths":{"total_tokens":"usage.total"}})
        result = parse_output(template,stdout)
        assert result["text"] == text and result["event_count"] == 2
        assert result["terminal_observed"] and result["token_usage"] == {"total_tokens":3}
