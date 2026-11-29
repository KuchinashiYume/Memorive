import pytest

from memorive.research.discovery import novelty_assessment_literature_discovery_library_relation_novelty as relations


@pytest.mark.parametrize("form", ["generator", "iterator", "list", "empty"])
def test_evidence_is_consumed_once_for_relation_id_and_reader(form):
    def build(refs):
        return relations.make_relation(
            {"candidate_id": "candidate"}, {"paper_id": "paper", "title": "A title"}, "POSSIBLE_DUPLICATE",
            evidence_method="TITLE_ONLY_REVIEW_SIGNAL", evidence_refs=refs, similar_dimensions=["title"],
            different_dimensions=["identity"], evidence_level="METADATA_ONLY", evidence_scope="METADATA_ONLY",
            reason_codes=["TITLE_MATCH_NOT_IDENTITY_PROOF"])
    source = ["b", "a", "b"]
    if form == "empty":
        with pytest.raises(relations.RelationResolutionError, match="RELATION_EVIDENCE_INCOMPLETE"):
            build(iter(()))
        return
    refs = (x for x in source) if form == "generator" else iter(source) if form == "iterator" else source
    assert build(refs) == build(["a", "b"])
