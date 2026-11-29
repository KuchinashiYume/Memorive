from dataclasses import replace
import pytest

from memorive.research.retrieval.document_context import bind_document_card, document_candidates, document_candidates_from_sidecar
from memorive.research.retrieval.structured_context import build_structured_context_pack


@pytest.mark.parametrize("mode", ["direct", "whole_document", "changed_text", "unranked", "merged"])
def test_context_respects_model_ranks_of_exact_single_chunks(mode):
    card = bind_document_card({"paper_id": "P", "data_ownership": "self"}, "P", "a" * 64)
    rows = [dict(paper_id="P", chunk_id=f"P#c000{i}", text=text, data_ownership="self",
                 ownership_revision=1, section_path="Results", block_type="paragraph")
            for i, text in enumerate(("Near evidence.", "Best evidence.", "More evidence."), 1)]
    if mode == "merged":
        rows[0]["text"] = "Two parts of"
        rows[1]["text"] = "one result."
    candidate_set = document_candidates_from_sidecar(rows, card, "P")
    candidates = tuple(replace(c, ranking_rank=rank if mode != "unranked" else None, distance=dist)
                       for c, rank, dist in zip(candidate_set.candidates, [2, 1], [.01, .99]))
    recalled = replace(candidate_set, candidates=candidates, final_active_count=2)
    if mode == "changed_text":
        rows[1]["text"] = "Later source version."
    if mode != "direct":
        recalled = document_candidates(recalled, rows, card)
    pack = build_structured_context_pack(recalled, "Which evidence?", facets=(), retrieval_mode="single_paper_extraction",
                                         token_hard_limit=2000)
    ranks = [(b.member_chunk_ids, b.source.get("ranking_rank")) for b in pack.blocks]
    if mode in {"direct", "whole_document"}:
        assert ranks[:2] == [(("P#c0002",), 1), (("P#c0001",), 2)], "lost original listwise order"
        assert all(b.rerank_score is None for b in pack.blocks)
    elif mode == "changed_text":
        assert ranks[0] == (("P#c0001",), 2), "lost original listwise order"
        assert (("P#c0002",), None) in ranks
    else:
        assert all(rank is None for _, rank in ranks)
    if mode == "whole_document":
        assert ranks[-1] == (("P#c0003",), None)
