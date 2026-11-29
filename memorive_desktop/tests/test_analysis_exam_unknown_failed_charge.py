import json
from pathlib import Path

import pytest

from memorive.exams.analysis import QualityAnalysisExamExecutor
from memorive.exams.analysis_reviewer.executor import QualityAnalysisReviewerExamSuccessorExecutor
from memorive.exams.common import AUTHORIZATION_SCHEMA


@pytest.mark.parametrize("executor_type", [QualityAnalysisExamExecutor, QualityAnalysisReviewerExamSuccessorExecutor])
@pytest.mark.parametrize("estimate", [None, 0, 0.125])
def test_failed_api_attempt_keeps_the_known_or_unknown_charge(executor_type, estimate, tmp_path, monkeypatch):
    exam = executor_type(scratch_root=tmp_path, quality_package="memorive.exams.evaluation",
                         reference_pack_root=tmp_path/"pack", api_request_cap=2)
    target = {"kind": "API", "model_name": "synthetic", "pricing_profile_sha256": "A"*64, "config_id": "cfg"}
    plan = {"plan_sha256": "B"*64, "status": "READY", "profile_kind": "API", "budget_cap_cny": 2.0,
            "cost_semantics": "FROZEN_PROFILE_ESTIMATE_CAP"}
    monkeypatch.setattr(exam, "plan", lambda *args: plan)
    authorization = {"schema_version": AUTHORIZATION_SCHEMA, "authorized": True, "plan_sha256": plan["plan_sha256"],
                     "cost_cap_cny": 2.0, "acknowledged_subscription_no_per_call_price": False}
    attempts = []
    def fail(**kwargs):
        attempts.append(kwargs["prompt"])
        return {"status": "FAILED", "reason": "SYNTHETIC_TERMINAL_ERROR", "provider_calls": 1, "external_model_calls": 1,
                "external_network_calls": 1, "execution_receipt": {"estimated_cost_cny": estimate,
                "token_usage": {"prompt_tokens": 3, "completion_tokens": 0}}}
    def run_one(run):
        exam._stable_provider_call(run_id=run.run_id, run_root=run.run_root, state=run.state, target=target,
                                   request={"phase": "synthetic"}, response_schema={"type": "object"},
                                   structured_chat=run.structured_chat, call_kind="SYNTHETIC")
    if executor_type is QualityAnalysisExamExecutor:
        monkeypatch.setattr(exam, "_load_analysis_inputs", run_one)
    else:
        monkeypatch.setattr(exam, "_load_sample", lambda ctx: {})
        monkeypatch.setattr(exam, "_run_reviewer_forms", run_one)
    result = exam.execute({}, target, {}, authorization=authorization, structured_chat=fail)
    assert result["reason"] == "SYNTHETIC_TERMINAL_ERROR"
    root = Path(result["exam_run_root"])
    saved = json.loads((root/"exam_failure.json").read_text(encoding="utf8"))
    receipt = json.loads((root/"receipts"/"call-01.json").read_text(encoding="utf8"))
    assert len(attempts) == saved["request_attempts"] == result["external_model_calls"] == 1
    assert saved["token_usage"] == {"prompt_tokens": 3, "completion_tokens": 0}
    assert receipt["estimated_cost_cny"] == estimate
    assert saved["estimated_cost_cny"] == result["estimated_cost_cny"] == estimate, "incomplete charge presented as total"
