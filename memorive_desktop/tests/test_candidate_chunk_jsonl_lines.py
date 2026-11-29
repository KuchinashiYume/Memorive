"""Search sidecars and candidate review/promotion accept the writer's literal Unicode JSON strings."""
import json

import pytest

from memorive.research.recommendations import candidate_review_cross_candidate_card_staging as staging
from memorive.research.recommendations import knowledge_promotion_cross_atomic_card_promotion as promotion
from memorive.research.retrieval import candidate_retrieval as retrieval


@pytest.mark.parametrize("entry", ["search", "staging", "promotion"])
def test_candidate_stages_preserve_structural_metadata_and_chunk_text(tmp_path, entry):
    folder = tmp_path / "[Paper] Title"
    folder.mkdir()
    chunks = folder / "[Chunks][Paper] Title.jsonl"
    rows = [dict(paper_id="Paper", chunk_id="c1", text="Body\u0085A\u2028B\u2029C", page_start=2, section_path="Methods"),
            dict(paper_id="Paper", chunk_id="c2", text="Other", block_type="table", page_start=4, page_end=5)]
    raw = ("\r\n\r\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\r\n").encode()
    chunks.write_bytes(raw)
    if entry == "search":
        cached = {}
        assert retrieval.resolve_chunk_metadata("Paper", "c2", tmp_path, cached) == {
            "metadata_status": "chunk_sidecar", "block_type": "table", "page_start": 4, "page_end": 5}
        assert retrieval.resolve_chunk_metadata("Paper", "c1", tmp_path, cached)["section_path"] == "Methods"
        assert retrieval.resolve_chunk_metadata("Paper", "absent", tmp_path, cached) == {"metadata_status": "unknown"}
    else:
        read = staging._load_chunks if entry == "staging" else promotion._read_chunks
        assert read(chunks) == rows
    assert chunks.read_bytes() == raw
