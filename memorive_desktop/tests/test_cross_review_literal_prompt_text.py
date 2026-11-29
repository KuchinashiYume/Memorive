from types import SimpleNamespace

import pytest

from memorive.documents.card_review import research_handoff_cross_analysis_review as review
from tests.modules.evidence_review import test_analysis_review as fixtures


@pytest.mark.parametrize("literal", ["__init__", "__CROSS_ANALYSIS_REVIEW_SCHEMA_JSON__", "__CROSS_ANALYSIS_REVIEW_VIEW_JSON__", "ordinary"])
def test_frozen_claim_arrives_as_its_own_text(literal):
    analysis = fixtures._analysis()
    analysis["executive_answer"] = f"The paper discusses {literal} in Python."
    calls = []
    def inspect(payload):
        view = payload["memorive_contract"]["view"]
        assert literal in payload["messages"][0]["content"] and view["claims"][0]["value"] == analysis["executive_answer"]
        calls.append(view)
        return fixtures._provider_response(fixtures._full_review(view),provider="deepseek", model="deepseek-v4-pro")
    result = review.run_cross_analysis_review_closure(analysis=analysis, evidence_snippets=fixtures._snippets(analysis),
        expected_primary_question=analysis["primary_question"],review_call=inspect)
    assert result.final_artifact == analysis and result.status == review.PASS and len(calls) == 1


@pytest.mark.parametrize("body,expected", [("__FIRST__", "PROMPT_MARKER_INVALID:synthetic:__SECOND__"),
    ("__FIRST__ __FIRST__ __SECOND__", "PROMPT_MARKER_INVALID:synthetic:__FIRST__"),
    ("__FIRST__ __SECOND__ __UNDECLARED__", "PROMPT_UNRESOLVED_MARKER:synthetic")])
def test_invalid_template_remains_reported(body, expected, monkeypatch):
    monkeypatch.setattr(review._PROMPTS,"get",lambda module: SimpleNamespace(body=body))
    with pytest.raises(review.CrossAnalysisReviewError,match=expected):
        review._render_prompt("synthetic",{"__FIRST__":{},"__SECOND__":[]})

@pytest.mark.parametrize("body", ["no fields", "__LEFT__"])
def test_empty_replacements_preserve_static_templates(body, monkeypatch):
    monkeypatch.setattr(review._PROMPTS,"get",lambda module: SimpleNamespace(body=body))
    if "__" in body:
        with pytest.raises(review.CrossAnalysisReviewError,match="PROMPT_UNRESOLVED_MARKER:synthetic"):
            review._render_prompt("synthetic",{})
    else:
        assert review._render_prompt("synthetic",{}) == body
