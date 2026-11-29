"""Offline CLI qualification must honor an unsuccessful process receipt even with a complete answer."""
from dataclasses import replace
from unittest import TestCase

import pytest
from tests.modules.model_gateway import test_codex_cli_adapter as codex
from tests.modules.model_gateway import test_gemini_cli_adapter as gemini


@pytest.mark.parametrize("provider", ["codex", "gemini"])
@pytest.mark.parametrize("reason", ["PROCESS_CANCELLED", "STDIN_WRITE_FAILED", None])
def test_adapter_preserves_the_process_error(provider, reason):
    harness = codex.Harness(TestCase()) if provider == "codex" else gemini.Harness()
    try:
        invocation, run = harness.run()
        assert run.receipt["exit_code"] == 0 and run.receipt["error_code"] is None
        if reason:
            # The core runner maps both reasons to the schema's process error.
            receipt = {**run.receipt, "error_code": "WORKSPACE_POLICY_VIOLATION", "killed": reason == "PROCESS_CANCELLED",
                       "extensions": {**run.receipt["extensions"], "runner_reason_code": reason}}
            run = replace(run, receipt=receipt)
        options = dict(logical_role="test_role", payload_schema_ref="schema:synthetic@v1")
        if provider == "codex":
            summary = harness.adapter.parse_event_stream(run.stdout, requested_model=invocation.requested_model, invocation=invocation)
            result = harness.adapter.normalize_final_output(run, final_output_path=invocation.final_output_path,
                                                            payload_schema=codex.PAYLOAD_SCHEMA, **options)
            decision = harness.adapter.qualification_projection(result, summary)
        else:
            summary = harness.adapter.parse_event_stream(run.stdout, invocation=invocation)
            result = harness.adapter.normalize_result(run, summary, payload_schema=gemini.PAYLOAD_SCHEMA, **options)
            decision = harness.adapter.offline_q2_projection(result, summary)
        assert summary["finish_status"] == "SUCCESS"
        assert result["error_code"] == run.receipt["error_code"]
        assert result["payload_valid"] is (reason is None)
        assert decision["qualification_eligible"] is (reason is None)
        if reason:
            assert not result["payload"] and run.receipt["error_code"] in decision["reason_codes"]
    finally:
        harness.close()
