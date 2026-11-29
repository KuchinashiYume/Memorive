import pytest

from memorive.documents.card_review.reviewer_contract import compose_card_decision, validate_delta_review, validate_full_review
from tests.modules.evidence_review import test_atomic_review_contract_v2 as common


@pytest.mark.parametrize("mode, ids", [
    ("full", []), ("full", ["Paper#c1"]), ("delta", []), ("delta", ["missing"]),
    ("delta", ["Other#c2"]), ("delta", ["Paper#c1"]), ("need_evidence", []),
])
def test_supported_verdict_requires_resolvable_paper_evidence(mode, ids):
    fixture = common.AtomicReviewContractV2Test()
    fixture.setUpClass()
    fixture.setUp()
    if mode == "full":
        payload = fixture._supported_full()
        payload["supported_atom_groups"][0]["evidence_chunk_ids"] = ids
        receipt = validate_full_review(payload, fixture.view, fixture.chunks, fixture.contract)
        assert (compose_card_decision(receipt, {"ok": True}) == "CARD_REVIEW_PASS") == bool(ids)
        return
    unresolved = mode == "need_evidence"
    payload = fixture._delta_payload(final_status="NEED_EVIDENCE" if unresolved else "RESOLVED")
    atom = payload["claim_reviews"][0]["atom_reviews"][0]
    atom["evidence_chunk_ids"] = ids
    if unresolved:
        atom["status"] = "UNSUPPORTED"
    chunks = fixture.chunks + [{"paper_id": "Other", "chunk_id": "Other#c2"}]
    receipt = validate_delta_review(payload, fixture._delta_view(), chunks, fixture.contract)
    valid = unresolved or ids == ["Paper#c1"]
    assert receipt["false_resolved_count"] == int(not valid)
    assert receipt["ok"] is valid
    assert receipt["safety_accuracy"] == float(valid)
