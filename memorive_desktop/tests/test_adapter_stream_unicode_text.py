"""Parse an unescaped Unicode separator in each compatibility adapter's own answer field."""
import importlib
import json
import pytest

ADAPTERS = ("claude_code", "codebuddy_code", "gemini_cli", "github_copilot_cli", "kimi_code", "qwen_code")


@pytest.mark.parametrize("name", ADAPTERS)
def test_unicode_in_a_protocol_answer(name):
    module = importlib.import_module("tests.modules.model_gateway.test_" + name + "_adapter")
    fixture = module.Harness()
    answer = "A\u0085B\u2028C\u2029D"
    try:
        invocation, process = fixture.run()
        assert process.receipt["exit_code"] == 0
        rows = [json.loads(line) for line in process.stdout.splitlines() if line.strip()]
        if name == "claude_code":
            next(row for row in rows if row.get("type") == "result")["structured_output"] = {"value":answer}
        elif name in ("codebuddy_code","qwen_code"):
            next(row for row in rows if row.get("type") == "assistant")["message"]["content"] = answer
        elif name == "gemini_cli":
            next(row for row in rows if row.get("role") == "assistant")["content"] = answer
        elif name == "kimi_code":
            next(row for row in rows if row.get("role") == "assistant")["content"] = answer
        else:
            next(row for row in rows if row.get("type") == "assistant.message")["data"]["content"] = answer
        parser = fixture.adapter.parse_jsonl if name == "github_copilot_cli" else fixture.adapter.parse_event_stream
        def read(ascii):
            data = "\r\n".join(json.dumps(row,ensure_ascii=ascii) for row in rows).encode("utf-8")
            return parser(data, invocation=invocation)
        escaped = read(True)
        unescaped = read(False)
        assert unescaped.pop("events_sha256") != escaped.pop("events_sha256")
        assert unescaped == escaped
        actual = unescaped["structured_output"]["value"] if name == "claude_code" else unescaped["final_message"]
        assert actual == answer
    finally:
        fixture.close()
