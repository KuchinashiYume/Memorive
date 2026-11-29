import pytest

from memorive.documents.card_review.atomic_repair import AtomicRepairContractError, apply_atomic_repairs, build_atomic_delta_view, validate_atomic_repairs
from tests.modules.evidence_review import test_atomic_repair_closure as common


@pytest.mark.parametrize("edit", ["repaired_field", "other_field", "none"])
def test_derived_delta_is_bound_to_the_applied_successor(edit):
    f = common.AtomicRepairClosureTest()
    f.setUp()
    bundle = f._bundle()
    application = apply_atomic_repairs(f.card, bundle, validate_atomic_repairs(f._valid_response(bundle), bundle, f.chunks))
    if edit == "repaired_field":
        application["card"]["method"][0] = "A later correction."
    elif edit == "other_field":
        application["card"]["research_question"] = "Another question?"
    args = (f.card, application, f.view, f.receipt, bundle, f.chunks)
    if edit == "none":
        assert build_atomic_delta_view(*args)["after_card_sha256"] == application["after_card_sha256"]
    else:
        with pytest.raises(AtomicRepairContractError, match="after hash mismatch"):
            build_atomic_delta_view(*args)
