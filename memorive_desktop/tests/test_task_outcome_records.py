"""What a task's outcome says when its worker records are missing, damaged or of an unexpected shape.

The task page, the inbox's processed list and the library read the outcome from worker_result.json and
worker_failure_receipt.json in the job folder (documents/workflow/outcome.py). A record that was never written is an
older task's and its checks show as not recorded; a record that is there and cannot be read is named with the kind
of error, and its checks show as unreadable.
"""
from __future__ import annotations

import json

import pytest

from memorive.documents.workflow.contracts import (
    ANALYSIS_FOR_CARD, BASE_CARD, CARD_WITH_ANALYSIS, TOPOLOGIES, processing_plan,
)
from memorive.documents.workflow.outcome import task_outcome

CARD_CHECK, ANALYSIS_CHECK = "04_CARD_CROSS_CHECK", "08_JUDGMENT_CROSS_CHECK"


def job(state, kind=CARD_WITH_ANALYSIS):
    version = 2 if kind == ANALYSIS_FOR_CARD else 1
    definition = {"processing_plan": {"version": version, "kind": kind},
                  "nodes": [{"node_id": node_id} for node_id in TOPOLOGIES[kind][0]]}
    return {"job_id": "job-1", "control_state": state,
            "snapshots": {"workflow_definition": {"content": definition}, "workflow_config": {"content": {}}}}


def test_a_delivered_task_without_a_result_record_shows_its_checks_as_not_recorded(tmp_path):
    outcome = task_outcome(job("SUCCEEDED"), tmp_path)
    assert outcome["checks"] == {CARD_CHECK: {"outcome": "NOT_RECORDED"}, ANALYSIS_CHECK: {"outcome": "NOT_RECORDED"}}
    assert outcome["record_problems"] == []


@pytest.mark.parametrize("record", [{}, {"metrics": None}, {"metrics": {}}, {"metrics": {"checks": None}}])
def test_a_result_record_without_checks_is_an_older_task_s(tmp_path, record):
    (tmp_path / "worker_result.json").write_text(json.dumps(record), encoding="utf-8")
    outcome = task_outcome(job("SUCCEEDED"), tmp_path)
    assert outcome["checks"] == {CARD_CHECK: {"outcome": "NOT_RECORDED"}, ANALYSIS_CHECK: {"outcome": "NOT_RECORDED"}}
    assert outcome["record_problems"] == []


def test_a_recorded_check_is_shown_as_recorded(tmp_path):
    record = {"metrics": {"checks": {CARD_CHECK: {"outcome": "CHECKED"}}}}
    (tmp_path / "worker_result.json").write_text(json.dumps(record), encoding="utf-8")
    outcome = task_outcome(job("SUCCEEDED"), tmp_path)
    assert outcome["checks"][CARD_CHECK] == {"outcome": "CHECKED"}
    assert outcome["checks"][ANALYSIS_CHECK] == {"outcome": "NOT_RECORDED"}
    assert outcome["record_problems"] == []


@pytest.mark.parametrize("content, error", [
    ('{"metrics": {"checks": ', "JSONDecodeError"),
    ('["not", "an", "object"]', "NOT_AN_OBJECT"),
    (json.dumps({"metrics": {"checks": [{"outcome": "CHECKED"}]}}), "METRICS_INVALID"),
    (json.dumps({"metrics": ["CHECKED"]}), "METRICS_INVALID"),
    (json.dumps({"metrics": []}), "METRICS_INVALID"),
    (json.dumps({"metrics": ""}), "METRICS_INVALID"),
    (json.dumps({"metrics": {"checks": []}}), "METRICS_INVALID"),
])
def test_a_damaged_result_record_is_named_and_its_checks_show_as_unreadable(tmp_path, content, error):
    (tmp_path / "worker_result.json").write_text(content, encoding="utf-8")
    outcome = task_outcome(job("SUCCEEDED"), tmp_path)
    unreadable = {"outcome": "RECORD_UNREADABLE"}
    assert outcome["checks"] == {CARD_CHECK: unreadable, ANALYSIS_CHECK: unreadable}
    assert outcome["record_problems"] == [{"record": "worker_result.json", "error": error}]


def test_a_check_the_task_was_set_to_skip_stays_skipped_when_the_record_is_damaged(tmp_path):
    (tmp_path / "worker_result.json").write_text("{", encoding="utf-8")
    outcome = task_outcome(job("SUCCEEDED"), tmp_path, overrides={CARD_CHECK: {"enabled": False}})
    assert outcome["checks"][CARD_CHECK] == {"outcome": "SET_TO_SKIP", "chosen_in": "TASK"}
    assert outcome["checks"][ANALYSIS_CHECK] == {"outcome": "RECORD_UNREADABLE"}


def test_a_damaged_failure_receipt_is_named_and_no_failed_step_is_made_up(tmp_path):
    (tmp_path / "worker_failure_receipt.json").write_text('{"error_node_id": ', encoding="utf-8")
    outcome = task_outcome(job("FAILED"), tmp_path)
    assert outcome["failed_node_id"] is None and outcome["reason_code"] is None
    assert outcome["record_problems"] == [{"record": "worker_failure_receipt.json", "error": "JSONDecodeError"}]
    assert outcome["checks"] == {}


def test_a_failure_receipt_that_was_never_written_is_no_problem(tmp_path):
    outcome = task_outcome(job("FAILED"), tmp_path)
    assert outcome["record_problems"] == [] and outcome["failed_node_id"] is None


@pytest.mark.parametrize("kind, disposition", [
    (BASE_CARD, "NOT_PLANNED"), (CARD_WITH_ANALYSIS, "PLANNED"), (ANALYSIS_FOR_CARD, "PLANNED"),
])
def test_the_analysis_disposition_follows_the_plan(tmp_path, kind, disposition):
    assert processing_plan(job("RUNNING", kind)["snapshots"]["workflow_definition"]["content"])["kind"] == kind
    assert task_outcome(job("RUNNING", kind), tmp_path)["analysis_disposition"] == disposition


def test_a_plan_of_a_newer_version_has_no_disposition(tmp_path):
    newer = job("RUNNING")
    newer["snapshots"]["workflow_definition"]["content"]["processing_plan"]["version"] = 99
    assert task_outcome(newer, tmp_path)["analysis_disposition"] is None
