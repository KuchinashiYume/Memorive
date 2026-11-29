import pytest

from memorive.exams.evaluation import analysis_exam, card_reviewer_exam


@pytest.mark.parametrize("artifact", ["analysis_summary", "reviews"])
@pytest.mark.parametrize("invalid", [[], {}, None])
def test_invalid_case_still_yields_the_complete_ordered_audit(artifact, invalid):
    form = {"cases": [{"case_id": key} for key in ("a", "b", "c")]}
    rows = [{"case_id": key} for key in ("b", invalid, "extra", "a", "a")]
    schema = {"properties": {artifact: {"type": "array", "items": {"type": "object", "properties": {"case_id": {"type": "string"}}}}}}
    response = {artifact: rows}
    if artifact == "reviews":
        result = card_reviewer_exam.audit_response(form=form, response=response, schema=schema)
        findings = result["findings"]
        assert result["unbound_row_count"] == 1
        assert result["status"] == "UNRECOVERABLE"
    else:
        result = analysis_exam.audit_analysis_artifact(form=form, response=response, schema=schema, artifact=artifact)
        findings = result["defects"]
        assert result["observed_bound_row_count"] == 4
        assert result["status"] == "FAIL_UNRECOVERABLE"
    assert result["missing_case_ids"] == ["c"]
    assert result["unknown_case_ids"] == ["extra"]
    assert result["identical_duplicate_case_ids"] == ["a"]
    order = next(item for item in findings if item["code"] == "CASE_ORDER_MISMATCH")
    assert order["observed"] == ["b", "a"]
    assert order["expected"] == ["a", "b"]
    assert result["repair_exact_set"] == ["c"]
