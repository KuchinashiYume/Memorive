from copy import deepcopy

import pytest

from memorive.documents.card_review.segmented_distill_repair import apply_targeted_repair, SegmentedRepairContractError
from tests.modules.evidence_review.test_segmented_repair import bundle, card, repair_response


@pytest.mark.parametrize("extra", ["13", "14", None])
def test_each_frozen_location_has_one_replacement(extra):
    candidate = card()
    original = deepcopy(candidate)
    response = repair_response()
    if extra is None:
        successor, receipt = apply_targeted_repair(card_candidate=candidate, repair_bundle=bundle(), repair_response=response)
        assert successor["fields"]["outcome"]["value"]["text"] == "13"
        assert receipt["target_pointers"] == ["/fields/outcome/value/text"]
    else:
        response["replacements"].append({**response["replacements"][0], "replacement": extra})
        with pytest.raises(SegmentedRepairContractError, match="REPAIR_TARGET_EXACT_SET_MISMATCH"):
            apply_targeted_repair(card_candidate=candidate, repair_bundle=bundle(), repair_response=response)
    assert candidate == original
