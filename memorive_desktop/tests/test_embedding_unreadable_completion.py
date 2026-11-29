"""Unreadable embedding receipts must remain recoverable from exactly matching stored texts."""
import json

import pytest

from memorive.documents.processing import chroma_durability as durability
from memorive.documents.processing import document_embed_embed as step
from tests.modules.document_processing.test_vectors_of_changed_text import PAPER, marker, paper


@pytest.mark.parametrize("damaged", [b"\xff\n", b"[]", b"null", b"42", b'{"incomplete":'])
@pytest.mark.parametrize("rows_present", [True, False])
def test_invalid_receipt_recovers_only_when_existing_vectors_match(paper, damaged, rows_present):
    paper.set_texts("a passage", "another passage")
    paper.embed()
    path = marker(paper)
    path.write_bytes(damaged)
    if not rows_present:
        collection, _ = step._open_collection("sandbox")
        collection.delete(where={"paper_id": PAPER})
    expected = {"status": "INVALID", "paper_id": PAPER, "path": str(path)}
    assert durability.embedding_checkpoint_status(paper.chunks) == expected
    recovered = durability.recover_embedding_checkpoint(paper.chunks)
    if rows_present:
        assert recovered == {**expected, "status": "READY", "source": "SQLITE_EXACT_TEXT_RECOVERY", "chunk_count": 2}
        assert json.loads(path.read_text("utf8"))["source"] == recovered["source"] and paper.complete()
    else:
        assert recovered == expected and path.read_bytes() == damaged and not paper.complete()
    assert paper.model.texts == ["a passage", "another passage"]
