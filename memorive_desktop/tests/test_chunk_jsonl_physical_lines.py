"""Chunk JSONL uses physical newlines. A Unicode separator in a record is literal data."""
import hashlib
import json

import pytest

from memorive.documents.processing import chroma_durability as durable
from memorive.documents.processing import pipeline
from tests.modules.document_processing.test_vectors_of_changed_text import PAPER, ids, paper


@pytest.mark.parametrize("end", [b"\n", b"\r\n", b"\r"])
@pytest.mark.parametrize("entry", ["pipeline", "direct", "durability"])
def test_unicode_in_valid_chunks_survives_public_embedding_and_resume(paper, end, entry):
    texts = ["first\u0085part", "next\u2028part", "final\u2029part"]
    keys = ids(1, 2, 3)
    rows = [dict(chunk_id=key, paper_id=PAPER, doc_type="note", data_ownership="self", text=text,
                 source_file="paper\u2028title.md") for key, text in zip(keys, texts)]
    # A blank physical row and an unterminated but complete last object also occur on hand-written imports.
    source = end.join([json.dumps(row, ensure_ascii=False).encode("utf8") for row in rows[:1]] + [b"  "]
                      + [json.dumps(row, ensure_ascii=False).encode("utf8") for row in rows[1:]])
    paper.chunks.write_bytes(source)
    if entry == "durability":
        assert durable._load_chunks(paper.chunks) == (PAPER, dict(zip(keys, texts)), hashlib.sha256(source).hexdigest().upper())
        assert paper.status() == "MISSING" and not paper.model.texts
        return
    if entry == "pipeline":
        result = pipeline.embed_from_chunks(paper.chunks)
        assert (result.status, result.paper_id, result.doc_type) == ("completed", PAPER, "note")
        summary = result.embed_summary
    else:
        summary = paper.embed()
    assert summary["count"] == summary["new_embedding_count"] == len(texts)
    assert paper.stored() == dict(zip(keys, texts)) and paper.model.texts == texts
    assert paper.status() == "READY" and paper.chunks.read_bytes() == source
