"""A recorded physical model dispatch counts even when its opportunity group is rejected."""
import pytest
from memorive.research.opportunities import finder
from test_research_opportunities import research, answer_from_prompt


@pytest.mark.parametrize("bad_groups, expected_status", [({1}, "PARTIAL"), ({2}, "PARTIAL"), ({1,2}, "FAILED"), (set(), "SUCCEEDED")])
def test_counts_include_rejected_groups(research, monkeypatch, bad_groups, expected_status):
    monkeypatch.setattr(finder.groups, "__defaults__", (2,))
    runtime = research.make(answer_from_prompt)
    service = runtime.host.service
    original = service.call
    def call(method, params):
        reply = original(method, params)
        if method == "settings.research_chat_execute" and len(service.prompts) in bad_groups:
            reply["response"] = {"opportunities": None}
        return reply
    monkeypatch.setattr(service, "call", call)
    state = research.run(runtime, "synthetic-run")
    assert state["status"] == expected_status
    assert len(service.prompts) == len(service.snapshots) == 2
    assert state["model_calls"] == state["paid_model_calls"] == len(service.prompts)
    if expected_status != "FAILED":
        assert state["result"]["model_calls"] == state["result"]["paid_model_calls"] == 2
        assert len(state["result"]["failed_groups"]) == len(bad_groups)
    else:
        assert state["error_code"] == "OPPORTUNITIES_RESPONSE_INVALID"
