"""An exact OCR cell uses the same modifier set in projection, routing and reports."""
import copy

import pytest

from memorive.documents.processing.ocr_qualification import (
    OCRQualificationContractError, explain_route, summarize_qualification_matrix)
from tests.modules.document_processing import test_ocr_qualification as fixtures


def cell(modifiers):
    return {**fixtures.RoutingAndReportingTest()._primary_cell(), "modifiers": list(modifiers)}


def key(row):
    return (row["candidate_key"], row["page_family"], tuple(row["modifiers"]), row["output_lane"])


def test_emitted_missing_cell_can_be_rechecked():
    row = cell(["blur", "skew"])
    missing = summarize_qualification_matrix([], expected_exact_keys=[key(row)])["missing_expected_cells"]
    assert summarize_qualification_matrix([row], expected_exact_keys=missing)["missing_expected_cells"] == []


def test_reordered_qualification_has_same_key():
    row = cell(["skew", "blur"])
    original = copy.deepcopy(row)
    summary = summarize_qualification_matrix([row], expected_exact_keys=[key(cell(["blur", "skew"]))])
    assert summary["method_result"] == "PASS" and original == row


def test_duplicate_permuted_keys():
    with pytest.raises(OCRQualificationContractError, match="QUALIFICATION_MATRIX_KEY_DUPLICATE"):
        summarize_qualification_matrix([cell(["skew", "blur"]), cell(["blur", "skew"])])


@pytest.mark.parametrize("mods, expected", [(["blur", "skew"], "claude_api_visual"), (["blur"], None)])
def test_route_matches_complete_set(mods, expected):
    decision = explain_route({"native_text_quality": "FAIL", "page_family_primary": "table_numeric",
                              "modifiers": mods, "data_ownership": "self"},
                             [cell(["skew", "blur"])], output_lane="LITERAL_OCR")
    assert decision["recommended_candidate"] == expected
    assert decision["activation_authorized"] is False and decision["visual_call_count"] == 0
