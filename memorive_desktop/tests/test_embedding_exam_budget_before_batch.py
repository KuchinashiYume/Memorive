from types import SimpleNamespace

import pytest

from memorive.exams.embedding.new_executor import QualityNewEmbeddingExamExecutor, _EmbeddingExamRun
from memorive.exams.common import _sha256


@pytest.mark.parametrize("estimate, expected", [(1, 1), (2, 1), (None, 1), (0.125, 2)])
def test_no_new_embedding_request_without_remaining_budget(tmp_path, estimate, expected):
    owner = QualityNewEmbeddingExamExecutor(scratch_root=tmp_path, quality_package="synthetic", reference_pack_root=tmp_path)
    state = dict(request_attempts=0, provider_calls=0, external_model_calls=0, external_network_calls=0,
                 external_process_launches=0, local_metadata_calls=0, estimated_cost_cny=0,
                 cost_estimate_complete=True, token_usage={"prompt_tokens": 0, "completion_tokens": 0})
    calls = []

    def respond(**kwargs):
        calls.append(kwargs["inputs"])
        digest = _sha256({"model": "example", "inputs": kwargs["inputs"], "purpose": "workflow_model_exam"})
        return dict(status="PASS", returned_model="example", provider_calls=1, external_network_calls=1,
                    external_model_calls=1, vectors=[[1]], execution_receipt={
                        "behavior_sha256": digest, "estimated_cost_cny": estimate, "token_usage": {"prompt_tokens": 1}})

    plan = {"profile_kind": "API", "profile_ref": "synthetic", "plan_sha256": "synthetic",
            "maximum_inputs_per_model_request": 1, "maximum_model_calls": 2, "budget_cap_cny": 1}
    run = _EmbeddingExamRun(target={"kind": "API"}, embedding_call=respond, plan=plan,
                            requested_model="example", started=0, run_id="example", run_root=tmp_path, state=state)
    run.assets = {"legacy_scorer": SimpleNamespace(validate_vectors=lambda *_args, **_kw: 1)}
    run.production_rows = [{"key": "doc", "text": "one"}]
    run.repeat_rows = [{"key": "repeat", "text": "one"}]
    try:
        owner._run_embedding_lanes(run)
        reason = None
    except ValueError as exc:
        reason = str(exc)
    assert len(calls) == expected, "an additional embedding batch was dispatched without available budget"
    assert reason == ("WORKFLOW_MODEL_EXAM_COST_CAP_NOT_VERIFIABLE_OR_EXCEEDED" if expected == 1 else None)
    assert state["provider_calls"] == expected and state["request_attempts"] == expected
    assert len(list((tmp_path / "claims").glob("*.json"))) == expected
    assert len(list((tmp_path / "receipts").glob("*.json"))) == expected
