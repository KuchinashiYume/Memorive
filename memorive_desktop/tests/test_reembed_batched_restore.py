"""Explicit re-embedding restores every previously stored vector without another model call."""
import json

import chromadb
import pytest

from memorive.documents.processing import document_chunk_chunk, document_clean_clean, document_embed_embed, pipeline
from memorive.documents.processing.errors import DocumentProcessingError
from memorive.platform.naming import folder_name


@pytest.mark.parametrize("second_batch_fails", [False, True])
def test_reembedding_restores_old_rows_within_the_store_batch_limit(tmp_path, monkeypatch, second_batch_fails):
    folder = tmp_path / folder_name("PAPER", "Title")
    folder.mkdir()
    raw = folder / "raw.md"
    raw.write_text("---\npaper_id: PAPER\ntitle: Title\ndoc_type: literature\ndata_ownership: self\n---\nNew text.", "utf8")
    monkeypatch.setattr(document_clean_clean, "library_root", lambda target: tmp_path)
    monkeypatch.setattr(document_chunk_chunk, "library_root", lambda target: tmp_path)
    monkeypatch.setattr(document_embed_embed, "_MAX_ADD_BATCH", 2)
    monkeypatch.setattr(pipeline, "_backup_dir", lambda target: tmp_path / "backup")
    client = chromadb.PersistentClient(path=str(tmp_path / "vectors"))
    try:
        col = client.create_collection("saved_papers", embedding_function=None)
        ids = ["P1", "P2", "P3"]
        meta = [{"paper_id": "PAPER", "i": i} for i in range(3)]
        emb = [[1.0, float(i)] for i in range(3)]
        docs = ["old first", "old second", "old last"]
        col.add(ids=ids, embeddings=emb, metadatas=meta, documents=docs)
        col.add(ids=["elsewhere"], embeddings=[[0., 1.]], metadatas=[{"paper_id": "OTHER"}], documents=["other"])
        add, batches, asks = col.add, [], []

        def bounded_add(**rows):
            batches.append(list(rows["ids"]))
            if len(rows["ids"]) > 2:
                raise ValueError("store batch limit is 2")
            if second_batch_fails and len(batches) == 2:
                raise OSError("restore interrupted")
            return add(**rows)

        def fail_embed(path, *, target):
            asks.append(path)
            raise DocumentProcessingError("synthetic model failed")

        monkeypatch.setattr(col, "add", bounded_add)
        monkeypatch.setattr(pipeline, "_open_collection", lambda target: col)
        monkeypatch.setattr(pipeline, "embed", fail_embed)
        result = pipeline.re_embed_from_rawmd(raw)
        assert len(asks) == 1 and result.status == "failed" and result.error_type == "DocumentProcessingError"
        assert col.get(where={"paper_id": "OTHER"})["documents"] == ["other"]
        assert batches == [["P1", "P2"], ["P3"]]
        kept = col.get(where={"paper_id": "PAPER"}, include=["documents", "metadatas", "embeddings"])
        n = 2 if second_batch_fails else 3
        assert kept["ids"] == ids[:n] and kept["documents"] == docs[:n]
        assert kept["metadatas"] == meta[:n] and kept["embeddings"].tolist() == emb[:n]
        backups = list((tmp_path / "backup").glob("*.json"))
        if second_batch_fails:
            assert "restore 失败" in result.stopped_at and len(backups) == 1
            snapshot = json.loads(backups[0].read_text("utf8"))
            assert (snapshot["ids"], snapshot["metadatas"], snapshot["documents"], snapshot["embeddings"]) == (ids, meta, docs, emb)
        else:
            assert "旧向量已恢复" in result.stopped_at and not backups
    finally:
        client.close()
