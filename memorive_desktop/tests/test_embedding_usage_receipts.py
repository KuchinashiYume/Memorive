import json
from datetime import datetime, timezone
from io import BytesIO
from types import SimpleNamespace

from memorive.desktop.accounting.product_controller import AccountingProductController
from memorive.models.validation import embeddings
from memorive.models.validation.runner import LiveModelValidationRunner
from tests.test_accounting_integration import LocalModels, _leaderboard, _settings, _write


def test_local_embedding_receipt_counts_input_without_generated_tokens(tmp_path, monkeypatch):
    model = "vector-model:latest"
    digest = "A" * 64
    counts = {"alpha": 3, "beta": 5}

    def respond(request, *, timeout):
        if request.get_method() == "GET":
            body = {"models": [{"model": model, "digest": digest}]}
        else:
            value, = json.loads(request.data)["input"]
            body = {"model": model, "embeddings": [[0.5, 1.0]], "prompt_eval_count": counts[value]}
        return BytesIO(json.dumps(body).encode())

    monkeypatch.setattr(embeddings, "build_opener", lambda *handlers: SimpleNamespace(open=respond))
    runner = LiveModelValidationRunner(credential_resolver=lambda ref: None,
        preferences_loader=lambda: {"proxy_mode": "NONE", "proxy_address": "", "request_timeout_seconds": 30},
        scratch_root=tmp_path)
    service = {"model_name": model, "model_digest": digest, "chat_endpoint": "http://localhost:11434/api/chat",
               "endpoint_kind": "ollama", "execution_eligible": True, "exact_identity_available": True}
    result = runner.execute_embeddings(profile_kind="LOCAL", service=service, model=service,
        inputs=list(counts), purpose="research_retrieval", timeout_seconds=30)
    assert result["status"] == "PASS"
    assert result["execution_receipt"]["token_usage"] == {"prompt_tokens": 8, "completion_tokens": 0}


def test_accounting_recovers_missing_embedding_usage_without_adding_requests(tmp_path):
    exam = tmp_path / "exam"
    ledger = exam / "model_call_ledger"
    stamp = datetime.now(timezone.utc).isoformat()
    for job, logical, physical in [("older", 0, 13), ("current", 7, 7)]:
        call = f"call-{job}"
        check = f"check-{job}"
        receipt = {"schema_version": "SettingsEmbeddingExecutionReceipt-v1", "execution_id": job,
                   "physical_call_ids": [check, call, "unrelated", "unreadable-usage", call], "token_usage": {"prompt_tokens": logical, "completion_tokens": 0}}
        _write(ledger / "executions" / f"{job}.post.json", {"execution_id": job, "profile_ref": "local:ollama:qwen",
               "status": "PASS", "recorded_at": stamp, "execution_receipt": receipt})
        _write(ledger / "transport" / f"{call}.post.json", {"execution_id": job, "http_method": "POST",
               "token_usage": {"prompt_tokens": physical}})
        _write(ledger / "transport" / f"{check}.post.json", {"execution_id": job, "http_method": "GET"})
    _write(ledger / "transport/unrelated.post.json", {"execution_id": "other", "http_method": "POST",
           "token_usage": {"prompt_tokens": 99}})
    _write(ledger / "transport/unreadable-usage.post.json", {"execution_id": "older", "http_method": "POST",
           "token_usage": "unknown"})
    controller = AccountingProductController(settings_provider=_settings, local_model_registry=LocalModels(),
        leaderboard_provider=_leaderboard, exam_root=exam, core_root=tmp_path / "core")
    projection = controller.call("accounting.get_projection_v3", {
        "scope": "ALL", "current_job_id": None, "time_range": "7D", "model_profile_ref": "ALL",
        "preferred_currency": "USD", "group_by": "MODEL_PROFILE"})
    assert projection["attempt_count"] == 2
    assert projection["tokens"]["input"] == 20
    assert projection["tokens"]["output"] == 0
