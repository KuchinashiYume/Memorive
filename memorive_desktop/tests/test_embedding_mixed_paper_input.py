"""Reject a mixed input before re-embedding or retiring an existing paper."""
import json

import pytest

from memorive.documents.processing.errors import DocumentProcessingError
from tests.modules.document_processing.test_vectors_of_changed_text import paper


def test_mixed_paper_file_preserves_the_previous_index_and_model_budget(paper, record_property):
    paper.set_texts("previous first", "previous second")
    paper.embed()
    old_chunks = paper.chunks.read_bytes()
    old_index = paper.stored()
    old_calls = list(paper.model.texts)
    marker_dir = paper.root / "embedding-checkpoints"
    old_markers = {p.name: p.read_bytes() for p in marker_dir.glob("*.json")}
    assert paper.complete() and len(old_index) == 2
    paper.set_texts("candidate first", "candidate second")
    rows = [json.loads(line) for line in paper.chunks.read_text("utf8").splitlines()]
    rows[1].update(paper_id="OTHER", chunk_id="OTHER#c0001")
    paper.chunks.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf8")
    with pytest.raises(DocumentProcessingError):
        paper.embed()
    record_property("extra_model_inputs", json.dumps(paper.model.texts[len(old_calls):]))
    record_property("stored_after_failure", json.dumps(paper.stored(), sort_keys=True))
    assert paper.model.texts == old_calls
    assert paper.stored() == old_index
    assert {p.name: p.read_bytes() for p in marker_dir.glob("*.json")} == old_markers
    assert not list((paper.root / "embedding-spool").glob("*"))
    paper.chunks.write_bytes(old_chunks)
    assert paper.status() == "READY" and paper.complete()
