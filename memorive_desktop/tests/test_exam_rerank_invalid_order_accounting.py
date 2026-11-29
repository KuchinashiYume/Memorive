"""An unusable ranking still consumed its one documented exam call."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from memorive.exams.common import AUTHORIZATION_SCHEMA
from memorive.exams.reranker.new_text_executor import QualityNewRerankerTextExamExecutor


@pytest.mark.parametrize("profile", ["LOCAL", "CLI"])
@pytest.mark.parametrize("rank, expected_error", [
    (0, "RERANKER_CLI_CANDIDATE_EXACT_SET_MISMATCH"),
    ("0", "RERANKER_CLI_CANDIDATE_INDEX_INVALID"),
])
def test_failed_exam_retains_the_sent_call(tmp_path, profile, rank, expected_error):
    pack = tmp_path / "synthetic-pack"
    (pack / "forms").mkdir(parents=True)
    (pack / "scoring").mkdir()
    (pack / "manifest.reference.json").write_text(json.dumps(
        {"status": "FROZEN_EXECUTABLE_REFERENCE_PACK", "pack_revision": "synthetic"}), encoding="utf8")
    (pack / "scoring/scoring_protocol.json").write_text("{}", encoding="utf8")
    exam = QualityNewRerankerTextExamExecutor(scratch_root=tmp_path / "scratch",
        quality_package="synthetic_exam", reference_pack_root=pack)
    for form in ("A", "B"):
        rows = [{"item_id": f"{form}-{family}-{i}", "family_id": family, "query": "fixture?",
                 "candidates": [{"candidate_id": "A", "text": "first"}, {"candidate_id": "B", "text": "second"}]}
                for family, count in exam.FAMILY_QUOTAS.items() for i in range(count)]
        (pack / "forms" / f"form_{form}.json").write_text(json.dumps({"items": rows}), encoding="utf8")
    exam._module = SimpleNamespace(inspect_reference_pack=lambda root: {"status": "PASS"})
    target = {"kind": profile, "connection_status": "AVAILABLE", "config_id": "synthetic",
              "model_name": "qwen3.8:27b-q4_K_M" if profile == "LOCAL" else "gpt-5.6-luna"}
    if profile == "LOCAL":
        target.update(endpoint_kind="ollama", structured_chat_adapter="EvaluationAssets_LOCAL_STRUCTURED_CHAT_V1",
                      capability="CHAT", execution_eligible=True, exact_identity_available=True,
                      chat_endpoint="http://127.0.0.1:1", model_digest="A"*64)
    else:
        target.update(adapter_id="codex_cli", thinking_mode="high", executable="offline.fixture",
                      cli_binary_sha256="B"*64, cli_version="fixture", cli_identity_authority_ref="fixture")
    node = {"node_id": "context_pack"}
    plan = exam.plan(node, target, {})
    assert plan["status"] == "READY"
    permission = {"schema_version": AUTHORIZATION_SCHEMA, "authorized": True, "plan_sha256": plan["plan_sha256"],
                  "cost_cap_cny": plan["budget_cap_cny"], "acknowledged_subscription_no_per_call_price": profile == "CLI"}
    calls = []
    def model(**request):
        calls.append(request)
        name = target["model_name"]
        receipt = {"schema_version": "SettingsStructuredChatExecutionReceipt-v2", "status": "PASS",
                   "profile_kind": profile, "purpose": request["purpose"], "requested_model": name,
                   "returned_model": name, "behavior_sha256": "C"*64, "response_sha256": "D"*64,
                   "token_usage": {"prompt_tokens": 27, "completion_tokens": 13}, "actual_cost": None,
                   "request_max_output_tokens": request["max_output_tokens"],
                   "max_output_tokens_mode": "PROVIDER_DEFAULT" if request["max_output_tokens"] is None else "EXPLICIT"}
        if profile == "CLI":
            receipt.update(route="CODEX_CLI_SUBSCRIPTION", region="OPENAI_MANAGED_UNDISCLOSED", egress="CODEX_CLI",
                           model_identity_evidence="DIRECT_CLI_REQUEST_BINDING_V1",
                           request_model_binding_status="EXACT_ARGV_BINARY_AND_FROZEN_ALLOWLIST",
                           request_model_binding_sha256="E"*64, cli_binary_sha256=target["cli_binary_sha256"],
                           cli_version="fixture", identity_authority_ref="fixture", estimated_cost_cny=None,
                           cost_evidence="SUBSCRIPTION_CLI_NO_PER_CALL_PRICE")
        else:
            receipt.update(route="OLLAMA_LOOPBACK", region="LOCAL_MACHINE", egress="LOOPBACK_ONLY",
                           model_identity_evidence="OLLAMA_EXACT_NAME_DIGEST_AND_RESPONSE_MODEL",
                           estimated_cost_cny=0.0, cost_evidence="LOCAL_COMPUTE_NO_PROVIDER_API_COST",
                           transport_diagnostic={"model_digest":target["model_digest"],"local_model_request_count":1})
        return {"schema_version": "SettingsStructuredChatRunnerResult-v1", "status": "PASS",
                "requested_model": name, "returned_model": name, "execution_receipt": receipt,
                "provider_calls": 1, "external_model_calls": 1, "external_process_launches": int(profile == "CLI"),
                "response": {"schema_version":"QualityNewLlmRerankResponse-v2","rank_01":0,"rank_02":rank}}
    def unexpected(**kwargs):
        pytest.fail("Dedicated worker should not be used for structured ranking")
    result = exam.execute(node, target, {}, authorization=permission, structured_chat=model, rerank_call=unexpected)
    assert len(calls) == 1 and result["reason"] == expected_error and result["score"] is None
    root = Path(result["exam_run_root"])
    failure = json.loads((root / "exam_failure.json").read_bytes())
    for row in (failure, result):
        assert row["request_attempts"] == row["physical_model_calls"] == row["external_model_calls"] == 1
        assert row["external_budget_calls"] == int(profile == "CLI")
        assert row["local_model_calls"] == int(profile == "LOCAL")
        assert row["token_usage"] == {"prompt_tokens":27, "completion_tokens":13}
    [attempt] = (root / "attempts").glob("*.json")
    assert json.loads(attempt.read_bytes())["execution_receipt"]["response_sha256"] == "D"*64
    assert not (root / "sample_score.json").exists()
