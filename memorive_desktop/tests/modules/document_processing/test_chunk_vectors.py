"""The vectors of a paper's chunks, kept once more for the search of research Q&A (documents/processing/chunk_vectors.py):
by step 02, and for papers an earlier version processed. A real Chroma store in a temporary folder; the embedding model
is a stand-in.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from types import SimpleNamespace

import numpy as np
import pytest

from memorive.documents.processing import chroma_durability as durability
from memorive.documents.processing import chunk_vectors
from memorive.documents.processing import document_embed_embed as embed_step
from memorive.documents.workflow.executor import CorePipelineExecutor


def vector(text):
    return [(b + 1) / 256 for b in hashlib.sha256(text.encode("utf-8")).digest()]


@pytest.fixture
def library(tmp_path, monkeypatch):
    """Papers whose chunks can be set and embedded; the stores lie in tmp_path."""
    if not str(tmp_path).isascii():
        pytest.skip("the vector store needs an ASCII path")
    monkeypatch.setenv("MEMORIVE_DOCUMENT_PROCESSING_SANDBOX_CHROMA_DIR", str(tmp_path / "store" / "chroma"))
    durability.forget_session_state_for_test()
    asked = []

    def gateway(slot, texts):
        asked.extend(texts)
        return {"embeddings": [vector(t) for t in texts], "provider_model_id": "BAAI/bge-m3", "embedding_model": embed_step.CANON_EMBED_MODEL}
    monkeypatch.setattr(embed_step, "model_gateway_embed", gateway)

    def embed(paper, *texts):
        chunks = tmp_path / f"{paper}.jsonl"
        chunks.write_text("".join(json.dumps({
            "paper_id": paper, "chunk_id": f"{paper}#c{n:04d}", "text": text, "data_ownership": "self",
            "source_anchor": {"source_sha256": "AB" * 32}}) + "\n" for n, text in enumerate(texts, 1)), encoding="utf-8")
        return embed_step.embed(chunks)
    return SimpleNamespace(embed=embed, asked=asked, file=chunk_vectors.file_for("sandbox"), root=tmp_path / "store")


def kept(library, paper):
    texts, rows = chunk_vectors.of_paper(library.file, paper)
    for text, row in zip(texts, rows):
        wanted = np.asarray(vector(text))
        assert row.dtype == np.float16 and np.allclose(row, wanted / np.linalg.norm(wanted), atol=1e-3)
    return texts


def test_step_02_keeps_each_chunk_with_its_vector(library):
    library.embed("DOC_A", "one", "two", "three")
    library.embed("DOC_B", "four")
    assert library.file == library.root / "chunk_vectors.sqlite3"
    assert kept(library, "DOC_A") == ["one", "two", "three"] and kept(library, "DOC_B") == ["four"]
    assert set(chunk_vectors.papers(library.file)) == {"DOC_A", "DOC_B"}
    with closing(sqlite3.connect(library.file)) as db:
        assert db.execute("SELECT source_sha256,model FROM papers WHERE paper_id='DOC_A'").fetchone() == ("AB" * 32, "bge-m3")


def test_a_paper_converted_again_has_the_vectors_of_its_new_text_only(library):
    library.embed("DOC_A", "one", "two", "three")
    library.embed("DOC_A", "one", "two changed")
    assert kept(library, "DOC_A") == ["one", "two changed"]


def test_step_02_is_done_also_when_they_cannot_be_kept(library, monkeypatch):
    library.embed("DOC_A", "one", "two")

    def full(*args, **more):
        raise OSError("disk full")
    with monkeypatch.context() as patched:
        patched.setattr(chunk_vectors, "keep", full)
        assert library.embed("DOC_A", "one", "two changed")["count"] == 2
    # Nothing stays that does not belong to the paper's text; the next start copies what Chroma has.
    assert chunk_vectors.of_paper(library.file, "DOC_A") is None and "DOC_A" not in chunk_vectors.papers(library.file)
    assert chunk_vectors.copy_from_chroma("sandbox") == 1 and kept(library, "DOC_A") == ["one", "two changed"]


def test_papers_an_earlier_version_processed_are_copied_once_and_no_model_is_asked(library):
    library.embed("DOC_A", *[f"text {n}" for n in range(12)])
    library.embed("DOC_B", "four")
    library.file.unlink()
    library.asked.clear()
    assert chunk_vectors.copy_from_chroma("sandbox") == 2 and library.asked == []
    assert kept(library, "DOC_A") == [f"text {n}" for n in range(12)] and kept(library, "DOC_B") == ["four"]
    before = chunk_vectors.papers(library.file)
    assert chunk_vectors.copy_from_chroma("sandbox") == 0 and chunk_vectors.papers(library.file) == before


def test_when_all_are_there_chroma_is_not_opened(library, monkeypatch):
    import chromadb
    library.embed("DOC_A", "one")
    monkeypatch.setattr(chromadb, "PersistentClient", lambda *a, **b: pytest.fail("opened"))
    assert chunk_vectors.copy_from_chroma("sandbox") == 0


def test_the_copy_stops_when_the_app_is_closed_and_goes_on_at_the_next_start(library):
    for name in ("DOC_A", "DOC_B", "DOC_C"):
        library.embed(name, f"text of {name}")
    library.file.unlink()
    answers = iter([False, True])
    assert chunk_vectors.copy_from_chroma("sandbox", stopped=lambda: next(answers)) == 1
    assert chunk_vectors.copy_from_chroma("sandbox") == 2 and len(chunk_vectors.papers(library.file)) == 3


def test_the_executor_goes_on_when_the_store_cannot_be_read(library, monkeypatch):
    def broken(*args, **more):
        raise RuntimeError("Error finding id")
    monkeypatch.setattr(chunk_vectors, "copy_from_chroma", broken)
    prepared = []
    executor = SimpleNamespace(prepare_vector_store=lambda: prepared.append(True))
    assert CorePipelineExecutor.keep_earlier_vectors(executor) == 0
    assert prepared == [True]


def test_without_any_processed_paper_there_is_nothing(library):
    assert chunk_vectors.copy_from_chroma("sandbox") == 0 and chunk_vectors.papers(library.file) == {}


def test_the_first_papers_may_be_several_at_the_same_time(library):
    # Each of them used to make the file, and SQLite does not wait while another does: two or three of nine were not kept.
    together = threading.Barrier(9)

    def keep(n):
        together.wait()
        chunk_vectors.keep(library.file, f"DOC_{n}", ["one"], [[1., 0.]], model="bge-m3")

    for _ in range(4):
        chunk_vectors.copy_from_chroma("sandbox")  # as the service does before any job
        with ThreadPoolExecutor(9) as pool:
            list(pool.map(keep, range(9)))
        assert len(chunk_vectors.papers(library.file)) == 9
        library.file.unlink()
