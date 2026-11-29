"""A page comparison can attach only that page's scorecards."""
import copy

import pytest

from memorive.documents.processing.ocr_qualification import OCRQualificationContractError, compare_page
from tests.modules.document_processing.test_ocr_qualification import output, scored


@pytest.mark.parametrize("field, other", [("page_id", "page-02"), ("source_image_sha256", "A" * 64)])
def test_same_candidate_other_page_is_rejected(field, other):
    answer = output()
    score = scored()
    score[field] = other
    originals = copy.deepcopy([answer, score])
    with pytest.raises(OCRQualificationContractError, match="COMPARE_PAGE_ANCHOR_MISMATCH"):
        compare_page([answer], [score])
    assert originals == [answer, score]


@pytest.mark.parametrize("legacy", [False, True])
def test_current_and_old_unanchored_scorecards(legacy):
    answer = output()
    score = scored()
    if legacy:
        score.pop("page_id")
        score.pop("source_image_sha256")
    projection = compare_page([answer], [score])
    assert projection["page_id"] == answer["page_id"]
    assert projection["candidate_outputs"][answer["candidate_key"]]["metrics"] == score["metrics"]
