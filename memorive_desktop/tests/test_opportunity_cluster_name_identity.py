import pytest

from memorive.research.opportunities import (
    SourceRejected, make_source_snapshot, validate_source_snapshot, with_content_hash,
)
from tests.modules.research_opportunities.test_research_opportunities_adversarial import build_bundle


def snapshot_inputs(bundle):
    snapshot = bundle["source_snapshot"]
    return {
        "snapshot_id": "clusters", "source_cutoff": snapshot["source_cutoff"],
        "cards": list(bundle["cards_by_id"].values()), "chunks_by_card": bundle["chunks_by_card"],
        "source_rights": {identity: "PUBLIC_SAFE_SYNTHETIC" for identity in bundle["cards_by_id"]},
        "service_contracts_registry_ref": snapshot["service_contracts_registry_ref"],
        "configuration_policy_ref": snapshot["configuration_policy_ref"],
        **{k: bundle[k] for k in ("trigger_receipt", "service_contracts_registry_hash", "configuration_policy_hash")},
    }


@pytest.mark.parametrize("duplicate", [True, False])
def test_builder_keeps_cluster_names_unique_after_normalization(duplicate):
    bundle = build_bundle()
    groups = {" first ": ["left-card"], "first" if duplicate else "second": ["gap-card", "right-card"]}
    if duplicate:
        with pytest.raises(SourceRejected, match="SOURCE_CLUSTER_ID_INVALID_OR_DUPLICATE"):
            make_source_snapshot(cluster_topk=groups, **snapshot_inputs(bundle))
    else:
        snapshot = make_source_snapshot(cluster_topk=groups, **snapshot_inputs(bundle))
        assert [c["cluster_id"] for c in snapshot["clusters"]] == ["first", "second"]


@pytest.mark.parametrize("duplicate", [True, False])
def test_reloaded_snapshots_preserve_cluster_identity(duplicate):
    bundle = build_bundle()
    snapshot = make_source_snapshot(cluster_topk={"first": ["left-card"], "second": ["gap-card", "right-card"]},
                                    **snapshot_inputs(bundle))
    if duplicate:
        snapshot["clusters"][1]["cluster_id"] = "first"
        for member in snapshot["members"]:
            member["cluster_id"] = "first"
        snapshot = with_content_hash(snapshot)
    args = {k: bundle[k] for k in ("cards_by_id", "chunks_by_card", "trigger_receipt",
                                    "service_contracts_registry_hash", "configuration_policy_hash")}
    if duplicate:
        with pytest.raises(SourceRejected, match="SOURCE_CLUSTER_ID_INVALID_OR_DUPLICATE"):
            validate_source_snapshot(snapshot, **args)
    else:
        validate_source_snapshot(snapshot, **args)
