"""The append-only operator receives a separate list from its caller and its readers."""
import pytest
from memorive.documents.card_review.review_orchestration import AppendOnlyReviewEventStore


@pytest.mark.parametrize("durable", [False, True])
def test_review_event_keeps_its_evidence_after_caller_or_reader_mutation(tmp_path, durable):
    path = tmp_path / "reviews.jsonl" if durable else None
    store = AppendOnlyReviewEventStore(path, sandbox_root=tmp_path)
    refs = ["evidence:original"]
    params = dict(job_id="r1", event_type="JOB_CREATED", expected_previous_head_hash="GENESIS",
                  actor_kind="OPERATOR", actor_ref="local", occurred_at="2026-01-01T00:00:00Z",
                  payload={"role":"local"}, dedupe_key="initial", reason_code="CREATE")
    first, repeated = store.append(**params, evidence_refs=refs)
    assert not repeated
    projection = store.projection("r1")
    refs.append("evidence:later")
    first["evidence_refs"].clear()
    assert store.projection("r1") == projection
    recorded, repeated = store.append(**params, evidence_refs=["evidence:original"])
    assert repeated and recorded["evidence_refs"] == ["evidence:original"]
    assert store.events("r1") == [recorded]
    if durable:
        reopened = AppendOnlyReviewEventStore(path, sandbox_root=tmp_path)
        assert reopened.projection("r1") == projection and reopened.events("r1") == [recorded]
