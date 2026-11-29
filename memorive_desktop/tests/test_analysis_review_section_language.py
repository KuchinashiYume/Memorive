"""The review warning and its section title use the same source language as the analysis."""
import pickle

import pytest

from memorive.research.analysis.types import AnalysisResult, disclaimer_for
from memorive.research.retrieval.review_qualifications import review_limitations


@pytest.mark.parametrize("supplied,canonical", [(None, "zh"), ("zh_CN", "zh"), ("Chinese", "zh"),
                                                 ("ja-JP", "ja"), ("Japanese", "ja"),
                                                 ("en-US", "en"), ("mul", "en")])
def test_review_qualifications_match_the_rest_of_the_saved_report(supplied, canonical):
    fact = {"paper_id": "SYNTHETIC", "location": "p. 3", "removed_claim": {"value": "21 ± 1"},
            "final_report_id": "review-17"}
    def render(locale):
        result = AnalysisResult("Q", (), (), (), (), (), disclaimer_for(locale), "model", "time",
                                review_limitations=review_limitations([fact], locale))
        return pickle.loads(pickle.dumps(result)).render(language=locale)
    observed = render(supplied)
    assert observed == render(canonical)
    assert "21 ± 1" in observed and "SYNTHETIC / p. 3" in observed and "review-17" in observed
    assert review_limitations([], supplied) == ()
