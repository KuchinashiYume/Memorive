"""A recovered embedding score records the hash of the result that actually supplied the score."""
import hashlib
import json
from types import SimpleNamespace

from memorive.exams import score_history
from memorive.exams.runner.workflow_exams import WorkflowExams
from memorive.platform.json_files import canonical_sha256


def test_recovered_score_and_source_digest_come_from_one_read(tmp_path, monkeypatch):
    node = {"node_id": "chunk_embedding"}
    target = {"kind": "LOCAL", "endpoint_kind": "ollama", "model_digest": "A" * 64,
              "profile_ref": "local:sample", "model_name": "sample"}
    folder = tmp_path / "workflow_exams" / "workflow-exam-sample"
    folder.mkdir(parents=True)
    plan = {"status": "READY", "exam_tier": {"tier": "FULL", "selected_count": 1, "full_count": 1},
            "node_id": node["node_id"], "profile_kind": "LOCAL", "profile_ref": target["profile_ref"],
            "model_name": target["model_name"], "model_digest": target["model_digest"], "executor_ref": "embedding",
            "maximum_model_calls": 1, "sample_revision": "sample", "exam_category_id": "embedding"}
    digest = canonical_sha256(plan)
    (folder / "plan.json").write_text(json.dumps(dict(plan, plan_sha256=digest)), encoding="utf-8")
    result = {"status": "PASS", "score": 85, "execution_outcome": "COMPLETED", "scorability": "SCOREABLE",
              "run_id": folder.name, "plan_sha256": digest, "requested_model": "sample", "returned_model": "sample",
              "sample_revision": "sample", "exam_category_id": "embedding", "provider_received_answer_key": False,
              "provider_received_gold": False, "external_model_calls": 1, "request_attempts": 1}
    saved = folder / "exam_result.json"
    original = (json.dumps(result, indent=2) + "\r\n").encode()
    saved.write_bytes(original)
    replacement = folder / "replacement.json"
    replacement.write_text(json.dumps(dict(result, score=10, status="FAIL")), encoding="utf-8")

    def hash_and_replace(value):
        # The plan is checked after loading the result and before recording the recovered score.
        if value == plan and replacement.exists():
            replacement.replace(saved)
        return canonical_sha256(value)

    def unexpected_call(*args, **kwargs):
        raise AssertionError("a recovered exam should not run again")

    monkeypatch.setattr(score_history, "canonical_sha256", hash_and_replace)
    executor = SimpleNamespace(EXECUTOR_REF="embedding", plan=unexpected_call, execute=unexpected_call)
    exams = WorkflowExams(runner=SimpleNamespace(scratch_root=tmp_path), executors=[executor])
    shown = exams.test_workflow_node(node, target)
    assert (shown["reason"], shown["score"]) == ("FROZEN_MODEL_EXAM_SCORE_REUSED", 85)
    assert json.loads(saved.read_bytes())["score"] == 10
    history = score_history.ExamScoreHistory(tmp_path / "workflow_exam_scores")
    record, = history.rows()
    assert record["source_exam_result_sha256"] == hashlib.sha256(original).hexdigest().upper()
    assert history.lookup(node, target, {"embedding"}) == record
