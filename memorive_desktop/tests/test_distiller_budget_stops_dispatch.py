from types import SimpleNamespace

import pytest

from memorive.exams.card_distiller.executor import QualityCardDistillerExamExecutor


@pytest.mark.parametrize("spent, previous, expected", [(1, 0, 1), (2, 0, 1), (1, 4, 1), (0.25, 4, 2)])
def test_exhaustion_stops_the_next_paid_shard(tmp_path, monkeypatch, spent, previous, expected):
    executor = QualityCardDistillerExamExecutor(
        scratch_root=tmp_path, reference_pack_root=tmp_path, quality_package="synthetic")
    executor._pricing_profile_path = tmp_path / "pricing"
    executor._pricing_profile_path.write_bytes(b"synthetic")
    state = dict(stage_calls=0, provider_calls=0, external_network_calls=0, external_model_calls=0,
                 external_process_launches=0, estimated_cost_cny=previous, cost_estimate_complete=True)
    target = {"kind": "API", "config_id": "fake", "model_name": "synthetic"}
    calls = []

    def reply(**kwargs):
        calls.append(kwargs["prompt"])
        binding = dict(requested_model="synthetic", returned_model="synthetic", status="PASS")
        return dict(**binding, schema_version="SettingsStructuredChatRunnerResult-v1", response={},
                    provider_calls=1, external_network_calls=1, external_model_calls=1, external_process_launches=0,
                    execution_receipt=dict(**binding, profile_kind="API", purpose="workflow_model_exam",
                        route="fake", region="fake", egress="fake", actual_cost=None, estimated_cost_cny=spent,
                        token_usage={"prompt_tokens": 1, "completion_tokens": 1}))

    def responses(stage):
        for index in range(2):
            executor._provider_call(run_id=stage.run_id, stage_root=stage.stage_root, state=stage.state,
                                    target=stage.target, prompt=str(index), response_schema={},
                                    structured_chat=stage.structured_chat, call_kind="INITIAL_FACT_MAP")
        raise RuntimeError("test reached end of dispatch")

    monkeypatch.setattr(executor, "_distiller_stage_responses", responses)
    with pytest.raises((RuntimeError, ValueError)) as error:
        executor._run_stage(modules={"protocol": SimpleNamespace(output_schema=lambda **_: {}), "repair": None},
                            run_id="offline", run_root=tmp_path, stage_name="stage", target=target,
                            forms={fid: {"cases": [{}], "packs": [{}]} for fid in ("A", "B")},
                            golds={}, budget_cap_cny=1, state=state, structured_chat=reply)
    assert len(calls) == expected, "a paid shard was sent after its stage budget was exhausted"
    assert str(error.value) == ("WORKFLOW_MODEL_EXAM_STAGE_COST_CAP_EXCEEDED" if expected == 1
                                else "test reached end of dispatch")
    assert state["provider_calls"] == expected
    assert state["estimated_cost_cny"] == previous + expected * spent
    assert len(list((tmp_path / "stage/claims").glob("*.json"))) == expected
    assert len(list((tmp_path / "stage/receipts").glob("*.json"))) == expected
