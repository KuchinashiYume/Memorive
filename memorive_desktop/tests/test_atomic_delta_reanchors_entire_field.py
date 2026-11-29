import pytest

from memorive.documents.card_review.atomic_repair import apply_atomic_repairs, build_atomic_delta_view, validate_atomic_repairs
from tests.modules.evidence_review import test_atomic_repair_closure as common


@pytest.mark.parametrize("field", ["method", "research_object", "key_results"])
def test_delta_checks_claims_whose_shared_field_anchor_changed(field):
    f = common.AtomicRepairClosureTest()
    f.setUp()
    anchor = next(claim for claim in f.view["claims"] if claim["claim_type"] == field + "_source_anchor")
    row = f.payload["atom_reviews"][0]
    row.update(claim_id=anchor["claim_id"], atom_id=anchor["atoms"][0]["atom_id"])
    bundle = f._bundle()
    response = f._valid_response(bundle)
    response["repairs"][0].update(action="reanchor", replacement=None)
    repairs = validate_atomic_repairs(response, bundle, f.chunks)
    application = apply_atomic_repairs(f.card, bundle, repairs)
    delta = build_atomic_delta_view(f.card, application, f.view, f.receipt, bundle, f.chunks)
    expected = {claim["claim_id"] for claim in f.view["claims"]
                if claim["claim_type"] in {field, field + "_source_anchor"}}
    actual = {claim["claim_id"] for claim in delta["claims"]}
    assert actual == expected
    assert set(delta["claim_target_map"]) == expected
    assert not delta["whole_card_scope"]
