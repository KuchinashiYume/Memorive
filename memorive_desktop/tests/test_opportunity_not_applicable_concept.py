import pytest

from memorive.research.opportunities import (
    EvidenceRejected, make_anchor_resolution_receipt, make_source_snapshot,
    project_comparison_concepts, validate_anchor_resolution_receipt, with_content_hash,
)
from tests.modules.research_opportunities.test_research_opportunities_adversarial import (
    build_bundle, make_card, Configuration_HASH, ServiceContracts_HASH,
)


@pytest.mark.parametrize("label,change", [
    ("not_applicable", None), ("NOT_APPLICABLE", None),
    ("fixed temperature", None), ("not_applicable", "with_anchor"),
    ("not_applicable", "wrong_value"), ("not_applicable", "wrong_kind"),
])
def test_inapplicable_binding_can_be_consumed_by_the_receipt(label, change):
    bundle = build_bundle()
    card, chunks = make_card("sample", condition=label)
    snapshot = make_source_snapshot(
        snapshot_id="s", source_cutoff="2026-01-01", cards=[card], chunks_by_card={"sample": chunks},
        source_rights={"sample": "PUBLIC_SAFE_SYNTHETIC"}, cluster_topk={"a": ["sample"]},
        trigger_receipt=bundle["trigger_receipt"], service_contracts_registry_ref="r",
        service_contracts_registry_hash=ServiceContracts_HASH, configuration_policy_ref="p",
        configuration_policy_hash=Configuration_HASH,
    )
    projection = project_comparison_concepts(card, chunks, snapshot)
    row = next(row for row in projection["concepts"] if row["concept"] == "intervention_factor")
    if change:
        binding = row["bindings"][0]
        if change == "with_anchor":
            binding["anchors"] = [{"chunk_id": "other", "quote": "other"}]
        elif change == "wrong_kind":
            binding["anchor_kind"] = "field_anchor"
        else:
            binding["value"] = "concrete treatment"
        with pytest.raises(EvidenceRejected):
            make_anchor_resolution_receipt(with_content_hash(projection))
        return
    receipt = make_anchor_resolution_receipt(projection)
    assert receipt["not_applicable_concept_count"] == int(label.casefold() == "not_applicable")
    validate_anchor_resolution_receipt(receipt, projection)
