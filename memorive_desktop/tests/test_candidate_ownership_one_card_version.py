"""A candidate's ownership and the card hash it cites come from the same version of the card.

Candidate retrieval (research/retrieval/candidate_retrieval.py) reads each card's front matter once
per retrieval; the ownership, its revision and the decision to send text to a reranker come from
that read. The card hash that names which card version stated the ownership
(ownership_basis_ref, card-sha256:...) was read from the file again later. When the card was
rewritten in between (a card review or the user saving it while the reranker runs), a candidate
reported the old card's ownership with the new card's hash.

The cards and the vector collection are made up; the retrieval is the real one. The reranker
rewrites the card while it scores, which is the moment between the two reads.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from memorive.research.retrieval import retrieve_candidates


class Collection:
    def __init__(self, records):
        self.records = records

    def count(self):
        return len(self.records)

    def get(self, *, where=None, include=None):
        return {"ids": [r["id"] for r in self.records]}

    def query(self, *, query_embeddings, n_results, include, where=None):
        rows = self.records[:n_results]
        return {"ids": [[r["id"] for r in rows]], "documents": [[r["document"] for r in rows]],
                "metadatas": [[r["metadata"] for r in rows]], "distances": [[r["distance"] for r in rows]]}


def card_text(revision):
    return (f"---\nreview_status: active\ndata_ownership: self\nownership_revision: {revision}\n"
            f"source_anchor:\n  paper_id: A\n  by_field:\n    method:\n      section_page: p1\n"
            f"      chunk_ids:\n        - A#c1\n---\nbody of revision {revision}\n").encode("utf-8")


def test_the_cited_card_hash_is_that_of_the_card_the_ownership_was_read_from(tmp_path, monkeypatch):
    for name, value in {"MEMORIVE_RUNTIME_LOG_LOG_DIR": str(tmp_path / "log"), "MEMORIVE_RETRIEVAL_TARGET_RECALL": "10",
                        "MEMORIVE_RETRIEVAL_PER_CARD_CAP": "3", "MEMORIVE_RETRIEVAL_MAX_OVERFETCH": "20",
                        "MEMORIVE_RETRIEVAL_RANK_MODE": "legacy_score",
                        "MEMORIVE_RETRIEVAL_RERANK_THRESHOLD": "0"}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("MEMORIVE_RETRIEVAL_RERANK_ENABLED", raising=False)
    folder = tmp_path / "library" / "[A] title"
    folder.mkdir(parents=True)
    card = folder / "[Card][A] title.md"
    first, second = card_text(1), card_text(2)
    card.write_bytes(first)

    def reranker(question, texts):
        card.write_bytes(second)  # the card is saved again while the reranker runs
        return [0.9 for _ in texts]

    records = [{"id": "A#c1", "document": "growth result", "distance": .1,
                "metadata": {"paper_id": "A", "chunk_id": "A#c1", "data_ownership": "self"}}]
    result = retrieve_candidates("How did growth change?", embed_fn=lambda q: [1.0, 0.0],
                                 collection=Collection(records), lib_root=Path(tmp_path / "library"),
                                 rerank_fn=reranker)
    (candidate,) = result.candidates
    assert candidate.ownership_revision == 1  # the version the reranking decision was made on
    assert candidate.ownership_basis_ref == f"card-sha256:{hashlib.sha256(first).hexdigest()}"
    assert candidate.ownership_assertion_ref == f"OS-CARD-{hashlib.sha256(first).hexdigest()[:24]}"
