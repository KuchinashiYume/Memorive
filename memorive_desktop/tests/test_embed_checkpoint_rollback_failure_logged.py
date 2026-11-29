"""When a paper's vectors are written but its embedding checkpoint cannot be saved, embed() deletes this
run's rows again and raises. If that delete fails too, the rows stay in Chroma under this run's id; this is
logged once and the raised error names the run id and both exception classes, never "already rolled back";
the same error is raised when the log itself cannot be written.
"""
from __future__ import annotations

import json

import pytest

from memorive.documents.processing import document_embed_embed as embed
from memorive.documents.processing.errors import VectorWriteVerifyError
from memorive.models.gateway import canonical_embed_model

SECRET = "C:/Users/someone/private paper.pdf"


class _Collection:
    """The calls embed() makes on a Chroma collection; delete fails as a locked store would."""

    def __init__(self):
        self.rows = {}

    def count(self):
        return len(self.rows)

    def get(self, ids=None, include=None, where=None):
        keys = [k for k in (ids if ids is not None else self.rows) if k in self.rows]
        keys = [k for k in keys if all(self.rows[k].get(f) == v for f, v in (where or {}).items())]
        return {"ids": keys, "metadatas": [self.rows[k] for k in keys]}

    def add(self, ids, embeddings, metadatas, documents):
        self.rows.update(zip(ids, metadatas))

    def delete(self, where):
        raise RuntimeError("database is locked: " + SECRET)


def _paper(tmp_path, monkeypatch):
    chunks = tmp_path / "P1 [Chunks].jsonl"
    chunks.write_text("\n".join(
        json.dumps({"chunk_id": f"P1-c{n}", "paper_id": "P1", "text": f"text {n}", "data_ownership": "self"})
        for n in range(3)), encoding="utf-8")
    col = _Collection()

    def gateway(slot, texts):
        return {"embeddings": [[1.0, 2.0]], "provider_model_id": "bge-m3",
                "embedding_model": canonical_embed_model("bge-m3")}

    def checkpoint_refused(*args, **kwargs):
        raise PermissionError("checkpoint held by another program: " + SECRET)

    monkeypatch.setattr(embed, "model_gateway_embed", gateway)
    monkeypatch.setattr(embed, "_open_collection", lambda target: (col, "chunks"))
    monkeypatch.setattr(embed, "ensure_chroma_writable", lambda target: None)
    monkeypatch.setattr(embed, "chroma_dir", lambda target: tmp_path / "chroma")
    monkeypatch.setattr(embed, "write_embedding_checkpoint", checkpoint_refused)
    return chunks, col


@pytest.mark.parametrize("logging_fails", [False, True])
def test_a_failed_rollback_after_a_failed_checkpoint_is_logged(tmp_path, monkeypatch, logging_fails):
    chunks, col = _paper(tmp_path, monkeypatch)
    entries = []

    def log_error(module, message, context=None, **kwargs):
        entries.append((module, message, context))
        if logging_fails and context.get("step") == "embed/回滚":
            raise OSError("log disk full")

    monkeypatch.setattr(embed, "log_error", log_error)
    with pytest.raises(VectorWriteVerifyError) as raised:
        embed.embed(chunks)
    run_id = next(iter(col.rows.values()))["embedding_run_id"]
    assert set(col.rows) == {"P1-c0", "P1-c1", "P1-c2"}  # the rows the failed delete left
    assert isinstance(raised.value.__cause__, RuntimeError)
    assert isinstance(raised.value.__cause__.__context__, PermissionError)
    text = str(raised.value)
    assert run_id in text and "PermissionError" in text and "RuntimeError" in text
    assert "已回滚" not in text

    rollback = [entry for entry in entries if entry[2].get("step") == "embed/回滚"]
    assert len(rollback) == 1
    module, message, context = rollback[0]
    assert module == "M1e"
    assert context["paper_id"] == "P1" and run_id in context["error"]
    assert SECRET not in message + json.dumps(context, ensure_ascii=False) + text
