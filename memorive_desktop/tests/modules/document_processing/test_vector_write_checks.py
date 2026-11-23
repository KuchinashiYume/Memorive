"""Checks around writing one paper's chunk vectors (document_embed_embed).

Before writing: every chunk needs an id, a paper id and text, ids are unique, the collection holds
no vectors from another embedding model or vector type, and none of the ids already exist. After
writing: every id reads back with this run's id, model and vector type; otherwise the run's rows
are deleted again. A chunk's checkpoint is kept only for a vector bge-m3 made. The collection here is a small in-memory stand-in with the calls these
checks make.
"""
from __future__ import annotations

import json

import pytest

from memorive.documents.processing import document_embed_embed as embed
from memorive.documents.processing.errors import (DocumentProcessingError, VectorDuplicateError, VectorModelConflictError,
                                        VectorWriteVerifyError)
from memorive.models.gateway import canonical_embed_model

MODEL, VTYPE = embed.CANON_EMBED_MODEL, embed.VECTOR_TYPE


class _Collection:
    def __init__(self, rows=None, *, short_read=False, fail_add=False):
        self.rows = dict(rows or {})
        self.short_read = short_read
        self.fail_add = fail_add
        self.deleted = []

    def count(self):
        return len(self.rows)

    def get(self, ids=None, include=None, where=None):
        keys = [k for k in (ids if ids is not None else self.rows) if k in self.rows]
        keys = [k for k in keys if all(self.rows[k].get(field) == value for field, value in (where or {}).items())]
        if self.short_read:
            keys = keys[:-1]
        return {"ids": keys, "metadatas": [self.rows[k] for k in keys]}

    def add(self, ids, embeddings, metadatas, documents):
        if self.fail_add:
            raise RuntimeError("disk full")
        self.rows.update(zip(ids, metadatas))

    def delete(self, where):
        run = where["embedding_run_id"]
        self.deleted.append(run)
        self.rows = {k: v for k, v in self.rows.items() if v.get("embedding_run_id") != run}


def _meta(run="run-1", **changes):
    value = {"embedding_run_id": run, "embedding_model": MODEL, "vector_type": VTYPE}
    value.update(changes)
    return value


# Records

def _records(*changes):
    rows = [{"chunk_id": f"P1-c{n}", "paper_id": "P1", "text": f"text {n}"} for n in range(3)]
    for index, change in changes:
        rows[index].update(change)
    return rows


def test_complete_records_with_unique_ids_pass():
    rows = _records()
    assert embed._validate_records(rows, [r["chunk_id"] for r in rows], "P1", "chunks.jsonl") is None


@pytest.mark.parametrize("change", [
    {"chunk_id": None}, {"chunk_id": " "}, {"chunk_id": 7},
    {"paper_id": None}, {"paper_id": ""},
    {"text": None}, {"text": "  "}, {"text": ["text"]},
])
def test_a_record_missing_its_id_paper_or_text_is_refused(change):
    rows = _records((1, change))
    with pytest.raises(DocumentProcessingError):
        embed._validate_records(rows, [r.get("chunk_id") for r in rows], "P1", "chunks.jsonl")


def test_a_repeated_chunk_id_is_refused():
    rows = _records((2, {"chunk_id": "P1-c0"}))
    with pytest.raises(VectorDuplicateError):
        embed._validate_records(rows, [r["chunk_id"] for r in rows], "P1", "chunks.jsonl")


# Before writing

@pytest.mark.parametrize("rows", [{}, {"other-c1": _meta("old")}, {"a": _meta("old"), "b": _meta("older")}])
def test_a_collection_of_the_same_model_and_type_may_take_more(rows):
    assert embed._check_rebuild_conflict(_Collection(rows), "chunks", "P1") is None


@pytest.mark.parametrize("rows", [
    {"a": _meta(embedding_model="other-model")},
    {"a": _meta(), "b": _meta(embedding_model=None)},
    {"a": {"embedding_run_id": "old", "vector_type": VTYPE}},
    {"a": None},
    {"a": _meta(vector_type="card_field")},
    {"a": _meta(), "b": {"embedding_run_id": "old", "embedding_model": MODEL}},
])
def test_a_collection_holding_another_model_or_vector_type_is_refused(rows):
    with pytest.raises(VectorModelConflictError):
        embed._check_rebuild_conflict(_Collection(rows), "chunks", "P1")


def test_a_collection_that_cannot_be_read_in_full_is_refused():
    with pytest.raises(VectorModelConflictError):
        embed._check_rebuild_conflict(_Collection({"a": _meta(), "b": _meta()}, short_read=True), "chunks", "P1")


def test_ids_already_in_the_collection_are_not_written_again():
    col = _Collection({"P1-c1": _meta("old")})
    with pytest.raises(VectorDuplicateError):
        embed._check_duplicates(col, ["P1-c0", "P1-c1"], "P1")
    assert embed._check_duplicates(col, ["P1-c0", "P1-c2"], "P1") is None


# After writing

IDS = ["P1-c0", "P1-c1"]


def test_a_complete_write_is_verified():
    col = _Collection({i: _meta() for i in IDS})
    assert embed._verify_written(col, IDS, "run-1", "P1") is None


@pytest.mark.parametrize("rows", [
    {"P1-c0": _meta()},
    {"P1-c0": _meta(), "P1-c1": _meta("run-2")},
    {"P1-c0": _meta(), "P1-c1": _meta(embedding_model="other-model")},
    {"P1-c0": _meta(), "P1-c1": _meta(vector_type="card_field")},
    {"P1-c0": _meta(), "P1-c1": {}},
])
def test_a_write_that_does_not_read_back_as_this_run_is_refused(rows):
    with pytest.raises(VectorWriteVerifyError):
        embed._verify_written(_Collection(rows), IDS, "run-1", "P1")


def _write(col, metadatas=None):
    embed._write_atomic(col, IDS, [[0.1], [0.2]], metadatas or [_meta(), _meta()], ["a", "b"], "run-1", "P1")


def test_a_verified_write_is_kept():
    col = _Collection({"other": _meta("old")})
    _write(col)
    assert set(col.rows) == {"other", *IDS} and col.deleted == []


@pytest.mark.parametrize("col, metadatas", [
    (_Collection({"other": _meta("old")}), [_meta(), _meta(vector_type="card_field")]),
    (_Collection({"other": _meta("old")}, fail_add=True), None),
])
def test_a_failed_write_removes_this_runs_rows_only(col, metadatas):
    with pytest.raises(VectorWriteVerifyError):
        _write(col, metadatas)
    assert col.deleted == ["run-1"] and set(col.rows) == {"other"}


# The model that answers

def _paper(tmp_path, monkeypatch, answers):
    """A paper of three chunks, embedded by a stand-in gateway that answers as the models named in answers."""
    chunks = tmp_path / "P1 [Chunks].jsonl"
    chunks.write_text("\n".join(json.dumps(dict(r, data_ownership="self")) for r in _records()), encoding="utf-8")
    col, asked = _Collection(), []

    def gateway(slot, texts):
        asked.append(texts[0])
        model = answers[len(asked) - 1]
        return {"embeddings": [[1.0, 2.0]], "provider_model_id": model, "embedding_model": canonical_embed_model(model)}

    monkeypatch.setattr(embed, "model_gateway_embed", gateway)
    monkeypatch.setattr(embed, "_open_collection", lambda target: (col, "chunks"))
    monkeypatch.setattr(embed, "ensure_chroma_writable", lambda target: None)
    monkeypatch.setattr(embed, "chroma_dir", lambda target: tmp_path / "chroma")
    monkeypatch.setattr(embed, "write_embedding_checkpoint", lambda *a, **k: None)
    return chunks, col, asked


def _checkpoints(tmp_path):
    return sorted(p for p in (tmp_path / "embedding-spool").rglob("*.json") if p.name != "manifest.json")


def test_another_models_vector_is_refused_before_its_checkpoint_is_written(tmp_path, monkeypatch):
    chunks, col, asked = _paper(tmp_path, monkeypatch, ["BAAI/bge-m3", "text-embedding-3-small"] + ["bge-m3:latest"] * 3)
    with pytest.raises(VectorModelConflictError):
        embed.embed(chunks)
    assert col.rows == {} and asked == ["text 0", "text 1"]
    assert len(_checkpoints(tmp_path)) == 1
    # Trying again with bge-m3 keeps the good chunk and asks for the other two only.
    assert embed.embed(chunks)["reused_checkpoint_count"] == 1
    assert asked[2:] == ["text 1", "text 2"] and {m["provider_model_id"] for m in col.rows.values()} == {"BAAI/bge-m3|bge-m3:latest"}


def test_a_checkpoint_an_earlier_version_wrote_for_another_model_is_not_used(tmp_path, monkeypatch):
    chunks, col, asked = _paper(tmp_path, monkeypatch, ["bge-m3"] * 2 + ["text-embedding-3-small"] + ["bge-m3"] * 2)
    with pytest.raises(VectorModelConflictError):
        embed.embed(chunks)
    row = json.loads(_checkpoints(tmp_path)[0].read_text(encoding="utf-8"))
    _checkpoints(tmp_path)[0].write_text(json.dumps(dict(row, provider_model_id="text-embedding-3-small", vector=[9.0])), encoding="utf-8")
    assert embed.embed(chunks)["reused_checkpoint_count"] == 1
    assert asked[3:] == ["text 0", "text 2"] and set(col.rows) == {"P1-c0", "P1-c1", "P1-c2"}
