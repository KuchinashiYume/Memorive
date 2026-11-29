from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from memorive.documents.card_review.review_orchestration.contracts import ReviewOrchestrationContractError
from tests.modules.evidence_review.test_review_orchestration import STAMP, _operator_job


@pytest.mark.parametrize("workers", [1, 2])
def test_claim_has_a_single_executor_owner(monkeypatch, workers):
    operator, spec, _, _ = _operator_job()
    job_id = spec["job_id"]
    observed_pending = Barrier(workers)
    projection = operator.store.projection
    calls = []

    def snapshot(job):
        value = projection(job)
        if value["job_state"] == "PENDING":
            observed_pending.wait(timeout=10)
        return value

    def execute(specification, attempt_id):
        calls.append((specification["job_id"], attempt_id))
        return dict(attempt_terminal="COMPLETED", review_verdict="PASS", external_calls=0,
                    cost_cny="0", orphan_count=0)

    def dispatch():
        try:
            operator.dispatch_once(job_id, occurred_at=STAMP, executor=execute)
        except ReviewOrchestrationContractError as exc:
            return exc.code
        return "COMPLETED"

    monkeypatch.setattr(operator.store, "projection", snapshot)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(dispatch) for _ in range(workers)]
        dispositions = [f.result(timeout=15) for f in futures]
    assert len(calls) == 1
    assert sorted(dispositions) == sorted(["COMPLETED"] + ["JOB_NOT_PENDING"] * (workers - 1))
    assert projection(job_id)["attempt_count"] == 1
    assert [event["event_type"] for event in operator.store.events(job_id)] == [
        "JOB_CREATED", "RUN_CLAIMED", "RUN_COMPLETED",
    ]
