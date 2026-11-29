import pytest
from memorive.exams.evaluation import card_reviewer_exam as exam


@pytest.mark.parametrize("token, should_exist", [("²", False), ("9" * 5000, False), ("0", True), ("１", True), ("-1", False), ("7", False)], ids=["superscript", "long-index", "zero", "decimal-alias", "negative", "out-of-range"])
def test_unresolvable_pointer_is_an_audit_finding(token, should_exist):
    case = {"case_id": "C", "candidate_card": {"items": ["first", "second"]}}
    pointer = "/candidate_card/items/" + token
    schema = {"properties": {"reviews": {"items": {"type": "object"}}}}
    response = {"reviews": [{"case_id": "C", "verdict": "FAIL", "target_pointer": pointer}]}
    result = exam.audit_response(form={"cases": [case]}, response=response, schema=schema)
    assert result["status"] == ("PASS" if should_exist else "REPAIRABLE")
    if should_exist:
        assert exam.resolve_json_pointer(case, pointer) == (True, case["candidate_card"]["items"][int(token)])
    else:
        assert result["repair_exact_set"] == ["C"]
        assert result["findings"][0]["observed"]["pointer_exists"] is False
