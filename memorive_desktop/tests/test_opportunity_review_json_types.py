import pytest

from memorive.documents.card_review import verify_opportunity_candidate
from memorive.research.opportunities import with_content_hash
from tests.modules.research_opportunities.test_research_opportunities_adversarial import build_bundle, verify_arguments


@pytest.mark.parametrize("field,value,expected", [
    ("human_decision_required", 1, "FAIL"),
    ("automatic_state_transition", 0, "FAIL"),
    ("revision", True, "FAIL"),
    ("revision", 1.0, "PASS"),
    ("automatic_state_transition", False, "PASS"),
])
def test_independent_report_preserves_field_types(field, value, expected):
    args = verify_arguments(build_bundle())
    args["candidate"] = with_content_hash(dict(args["candidate"], **{field: value}))
    report = verify_opportunity_candidate(**args)
    assert report["verification_result"] == expected, "field comparison"
    check = next(row for row in report["field_checks"] if row["field"] == "candidate." + field)
    assert check["pass"] == (expected == "PASS")

def test_nested_comparison_keeps_the_report_bound_to_its_reviewed_flag():
    args = verify_arguments(build_bundle())
    assessment = next(iter(args["assessments_by_ref"].values()))
    assessment["concept_results"][0]["expected_reviewed"] = 1
    report = verify_opportunity_candidate(**args)
    assert report["verification_result"] == "FAIL", "field comparison"
    assert any(row["field"].endswith(".concept_results") and not row["pass"] for row in report["field_checks"])
