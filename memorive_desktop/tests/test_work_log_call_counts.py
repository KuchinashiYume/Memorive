"""How many model calls the work log shows for each document task (desktop/work_log/call_counts.py).

- A document job may refuse a model's answer after the call ledger recorded the call; the job's own call file
  then records the same execution again. It is one call.
- Connection checks (purpose verify_*) reach the provider and count.
- A record that names no model profile is left out, and the counts say they may be short.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path

from memorive.desktop.work_log.call_counts import JobCallCounts


class LocalModels:
    def call(self, method, params):
        assert method == "local_models.bootstrap" and params == {}
        return {"recognized_models": [{"profile_ref": "local:ollama:qwen", "model_name": "qwen3:8b",
                                       "execution_eligible": True}]}


def _settings():
    return {"revision": 4, "settings": {
        "model_services": [{"config_id": "api:deepseek:flash", "provider": "DeepSeek", "model_name": "deepseek-v4-flash",
                            "connection_status": "AVAILABLE"}],
        "cli_services": [{"adapter_id": "codex_cli", "enabled": True,
                          "models": [{"profile_ref": "cli:codex:luna", "model_name": "gpt-5.6-luna"}]}]}}


def _write(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def _call(execution_id, status, purpose, *, profile_ref="api:deepseek:flash", job_id="job-1"):
    return {"execution_id": execution_id, "profile_ref": profile_ref, "purpose": purpose, "status": status,
            "job_id": job_id, "recorded_at": datetime.now(timezone.utc).isoformat(),
            "execution_receipt": {"status": status, "execution_id": execution_id,
                                  "token_usage": {"prompt_tokens": 10, "completion_tokens": 5}}}


def _counts(root):
    return JobCallCounts(settings_provider=_settings, local_model_registry=LocalModels(),
                         exam_root=root / "exam", core_root=root / "core").counts()


def test_a_call_recorded_twice_counts_once_and_a_connection_check_counts(tmp_path):
    ledger = tmp_path / "exam" / "model_call_ledger" / "executions"
    _write(ledger / "e1.post.json", _call("E1", "PASS", "core_document_processing"))
    _write(tmp_path / "core" / "job-1" / "model_calls" / "call-000017.post.json",
           _call("E1", "FAILED", "core_document_processing", job_id=None))
    _write(ledger / "e2.post.json", _call("E2", "PASS", "verify_api_model"))
    _write(ledger / "e3.post.json", _call("E3", "PASS", "research_retrieval", profile_ref="local:ollama:qwen"))
    assert _counts(tmp_path) == {"job-1": {"model_calls": 3, "external_model_calls": 2, "model_call_counts_complete": True}}


def test_a_task_folder_names_the_task_and_a_removed_profile_still_counts(tmp_path):
    _write(tmp_path / "core" / "job-2" / "logic_calls" / "call-000001.post.json",
           {"profile_ref": "cli:removed", "profile_kind": "CLI", "status": "PASS",
            "execution_receipt": {"requested_model": "old-model", "token_usage": {}}})
    assert _counts(tmp_path) == {"job-2": {"model_calls": 1, "external_model_calls": 1, "model_call_counts_complete": True}}


def test_a_record_without_a_profile_is_left_out_and_the_counts_may_be_short(tmp_path):
    exam = tmp_path / "exam"
    _write(exam / "model_call_ledger" / "executions" / "e1.post.json", _call("E1", "PASS", "core_document_processing"))
    _write(exam / "workflow_exams" / "exam-1" / "attempts" / "call-01.json", {
        "physical_call_id": "call-01", "profile_kind": "API", "recorded_at": datetime.now(timezone.utc).isoformat(),
        "execution_receipt": {"status": "PASS", "requested_model": "deepseek-v4-flash",
                              "token_usage": {"prompt_tokens": 100, "completion_tokens": 20}}})
    assert _counts(tmp_path) == {"job-1": {"model_calls": 1, "external_model_calls": 1, "model_call_counts_complete": False}}
