import json

import pytest

from memorive.documents.card_review.reviewer_contract import validate_full_review, compose_card_decision
from tests.modules.evidence_review import test_atomic_review_contract_v2 as common


@pytest.mark.parametrize("serialization", ["original", "sorted", "reversed", "missing", "extra"])
def test_coverage_object_survives_json_serialization(serialization):
    fixture = common.AtomicReviewContractV2Test()
    fixture.setUpClass()
    fixture.setUp()
    payload = fixture._supported_full()
    if serialization == "sorted":
        payload = json.loads(json.dumps(payload, sort_keys=True))
    elif serialization == "reversed":
        payload["coverage"] = dict(reversed(payload["coverage"].items()))
    elif serialization == "missing":
        del payload["coverage"]["method"]
    elif serialization == "extra":
        payload["coverage"]["other"] = "SUPPORTED"
    receipt = validate_full_review(payload, fixture.view, fixture.chunks, fixture.contract)
    if serialization in {"missing", "extra"}:
        assert receipt["errors"] == ["COVERAGE_FIELDS_INCOMPLETE"]
        assert compose_card_decision(receipt, {"ok": True}) == "HUMAN_REQUIRED"
    else:
        assert receipt["errors"] == []
        assert compose_card_decision(receipt, {"ok": True}) == "CARD_REVIEW_PASS"
