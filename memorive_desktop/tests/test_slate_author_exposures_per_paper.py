import pytest

from memorive.research.discovery import slate
from memorive.research.discovery.desktop import _slate_inputs


def inputs():
    targets = {channel: 2 if channel == "CORE" else 0 for channel in slate.CHANNELS}
    config = {"count": 2, "exposure_limits": {"author": 2, "direction_share": None}}
    directions = [dict(id="dir", name="Research", revision=1, channels=["CORE"], query="local records")]
    return _slate_inputs("local-run", config, directions, targets)


def fact(index, authors):
    metadata = {"authors": authors, "institutions": [], "journal_id": None, "source_id": "adapter",
                "primary_direction_id": "dir", "source_available": True, "feedback_eligible": True,
                "evidence_completeness": 1, "manifestation_fitness": 1, "timeliness": 2 - index,
                "access_posture": "METADATA_ONLY", "evidence_refs": ["proof"],
                "query_recall_evidence": [dict(channel="CORE", direction_id="dir", query_sha256="q", evidence_ref="proof")]}
    return slate.seal_object(dict(candidate_id=str(index), work_cluster_id="work" + str(index),
                                  canonical_identity=str(index), ranking_metadata=metadata,
                                  state_axes={"identity_status": "VERIFIED"}, relation_refs=[],
                                  novelty_axes={"library_new": "TRUE", "first_seen_new": "TRUE"}))


@pytest.mark.parametrize("names", [["A", "A"], ["A", "A", "A"], ["A"], ["A", "B"]])
def test_one_selected_paper_counts_once_toward_each_author_cap(names):
    context, plan = inputs()
    papers = [fact(0, names), fact(1, ["A"])]
    composed = slate.compose_slate(papers, context, plan)["slate"]
    assert [row["candidate_id"] for row in composed["selected"]] == ["0", "1"]
    assert composed["caps"]["observed_counts"]["author"]["A"] == 2
    assert not composed["caps"]["rejected_by_cap"]
