"""A paper that was converted again: its stored vectors count only while they belong to the text it has now.

Chunk ids are sequence numbers (P#c0001 ...), so a second conversion with other words gives the same ids.
Comparing ids alone took the old vectors for done, and the paper was searched by text it no longer had;
one chunk more or less made the step fail for good. These tests use a real Chroma store in a temporary
folder and a stand-in for the embedding model.
"""
from __future__ import annotations

import hashlib
import json
from types import SimpleNamespace

import pytest

from memorive.documents.processing import chroma_durability as durability
from memorive.documents.processing import document_embed_embed as embed_step
from memorive.documents.processing.errors import VectorDuplicateError, VectorWriteVerifyError
from memorive.documents.workflow.executor import CorePipelineExecutor

PAPER = "DOC_MADEUP"


class Model:
    def __init__(self, fail_at=None):
        self.texts = []
        self.fail_at = fail_at

    def __call__(self, slot, texts):
        if self.fail_at is not None and len(self.texts) == self.fail_at:
            raise RuntimeError("the model service is away")
        self.texts.extend(texts)
        digest = hashlib.sha256(texts[0].encode("utf-8")).digest()
        return {"embeddings": [[(b + 1) / 256 for b in digest]], "provider_model_id": "BAAI/bge-m3",
                "embedding_model": embed_step.CANON_EMBED_MODEL}


@pytest.fixture
def paper(tmp_path, monkeypatch):
    """A paper whose chunks can be set, embedded and looked up; the store lies in tmp_path."""
    if not str(tmp_path).isascii():
        pytest.skip("the vector store needs an ASCII path")
    monkeypatch.setenv("MEMORIVE_DOCUMENT_PROCESSING_SANDBOX_CHROMA_DIR", str(tmp_path / "store" / "chroma"))
    durability.forget_session_state_for_test()
    folder = tmp_path / "library" / f"[{PAPER}] Made up"
    folder.mkdir(parents=True)
    (folder / f"[CleanMD][{PAPER}] Made up.md").write_text("text", encoding="utf-8")
    chunks = folder / f"[Chunks][{PAPER}] Made up.jsonl"
    model = Model()
    monkeypatch.setattr(embed_step, "model_gateway_embed", lambda slot, texts: it.model(slot, texts))

    def set_texts(*texts):
        chunks.write_text("".join(json.dumps({
            "paper_id": PAPER, "chunk_id": f"{PAPER}#c{n:04d}", "text": text, "data_ownership": "self",
        }) + "\n" for n, text in enumerate(texts, 1)), encoding="utf-8")

    def stored():
        collection, _ = embed_step._open_collection("sandbox")
        got = collection.get(where={"paper_id": PAPER}, include=["documents"])
        return dict(zip(got["ids"], got["documents"]))

    def complete():
        executor = SimpleNamespace(chroma_dir=tmp_path / "store" / "chroma", _one=CorePipelineExecutor._one)
        executor._paper_folder = lambda paper_id, required=True: folder
        executor._load_chunks = lambda f, p: CorePipelineExecutor._load_chunks(executor, f, p)
        return CorePipelineExecutor._document_processing_complete(executor, PAPER)

    it = SimpleNamespace(chunks=chunks, model=model, set_texts=set_texts, stored=stored, complete=complete,
                         embed=lambda: embed_step.embed(chunks), root=tmp_path / "store",
                         status=lambda: durability.embedding_checkpoint_status(chunks)["status"])
    return it


def ids(*numbers):
    return [f"{PAPER}#c{n:04d}" for n in numbers]


def test_vectors_of_the_same_text_count_as_done(paper):
    paper.set_texts("one", "two")
    paper.embed()
    assert paper.complete() and paper.status() == "READY"
    with pytest.raises(VectorDuplicateError):
        paper.embed()
    assert paper.model.texts == ["one", "two"]


def test_other_words_under_the_same_ids_are_not_done_and_get_new_vectors(paper):
    paper.set_texts("the contact angle rose", "two")
    paper.embed()
    paper.set_texts("the wetting number rose", "two")
    assert not paper.complete()
    paper.embed()
    assert paper.complete() and paper.status() == "READY"
    assert paper.stored() == dict(zip(ids(1, 2), ["the wetting number rose", "two"]))


@pytest.mark.parametrize("texts", [("one", "two", "three"), ("one",), ("one", "two changed", "three")])
def test_more_or_fewer_chunks_replace_the_earlier_vectors_of_the_paper(paper, texts):
    paper.set_texts("one", "two")
    paper.embed()
    paper.set_texts(*texts)
    assert not paper.complete()
    paper.embed()
    assert paper.complete()
    assert paper.stored() == dict(zip(ids(1, 2, 3), texts))


def test_another_papers_vectors_stay(paper):
    paper.set_texts("one")
    paper.embed()
    collection, _ = embed_step._open_collection("sandbox")
    before = collection.get(ids=ids(1), include=["metadatas"])["metadatas"][0]
    collection.add(ids=["OTHER#c0001"], embeddings=[[0.5] * 32], documents=["other"],
                   metadatas=[{**before, "paper_id": "OTHER", "chunk_id": "OTHER#c0001"}])
    paper.set_texts("one changed")
    paper.embed()
    assert collection.get(ids=["OTHER#c0001"])["documents"] == ["other"]


def test_while_the_model_is_away_the_earlier_vectors_stay_and_paid_chunks_are_kept(paper):
    paper.set_texts("one", "two")
    paper.embed()
    paper.set_texts("new one", "new two")
    paper.model = Model(fail_at=1)
    with pytest.raises(RuntimeError):
        paper.embed()
    assert paper.stored() == dict(zip(ids(1, 2), ["one", "two"])) and not paper.complete()
    paper.model = Model()
    paper.embed()
    assert paper.model.texts == ["new two"]
    assert paper.complete()


def test_an_interruption_between_removing_and_writing_costs_no_second_payment(paper, monkeypatch):
    paper.set_texts("one", "two")
    paper.embed()
    paper.set_texts("new one", "new two")

    def stop(*_args, **_kwargs):
        raise SystemExit("power loss")

    with monkeypatch.context() as patch:
        patch.setattr(embed_step, "_write_atomic", stop)
        with pytest.raises(SystemExit):
            paper.embed()
    assert paper.stored() == {} and not paper.complete()
    paper.model = Model()
    paper.embed()
    assert paper.model.texts == [] and paper.complete()


def test_after_an_interruption_the_marker_of_the_same_text_from_before_does_not_count(paper, monkeypatch):
    """The text went back to what it had been: its marker of then, with no vectors stored, said it was done."""
    for texts in (("one", "two"), ("new one", "new two")):
        paper.set_texts(*texts)
        paper.embed()
    paper.set_texts("one", "two")

    def stop(*_args, **_kwargs):
        raise SystemExit("power loss")

    with monkeypatch.context() as patch:
        patch.setattr(embed_step, "_write_atomic", stop)
        with pytest.raises(SystemExit):
            paper.embed()
    assert paper.stored() == {} and not paper.complete() and paper.status() == "MISSING"
    paper.model = Model()
    paper.embed()
    assert paper.model.texts == [] and paper.complete()


def test_after_an_interruption_in_the_middle_of_writing_the_rest_is_written_unpaid(paper, monkeypatch):
    paper.set_texts("one", "two")
    paper.embed()
    paper.set_texts("new one", "new two", "three")

    def half(col, chunk_ids, vectors, metadatas, documents, *_rest):
        col.add(ids=chunk_ids[:1], embeddings=vectors[:1], metadatas=metadatas[:1], documents=documents[:1])
        raise SystemExit("power loss")

    with monkeypatch.context() as patch:
        patch.setattr(embed_step, "_write_atomic", half)
        with pytest.raises(SystemExit):
            paper.embed()
    assert not paper.complete()
    paper.model = Model()
    paper.embed()
    assert paper.model.texts == [] and paper.complete()


def test_a_removal_that_leaves_vectors_behind_stops_before_writing(paper, monkeypatch):
    paper.set_texts("one", "two")
    paper.embed()
    paper.set_texts("new one", "new two")
    real = embed_step._open_collection

    class Stuck:
        def __init__(self, collection):
            self._collection = collection

        def __getattr__(self, name):
            return getattr(self._collection, name)

        def delete(self, **_):
            pass

    monkeypatch.setattr(embed_step, "_open_collection", lambda target: (Stuck(real(target)[0]), "made-up"))
    with pytest.raises(VectorWriteVerifyError):
        paper.embed()
    monkeypatch.undo()


# Markers of finished embedding

def marker(paper):
    [path] = [p for p in (paper.root / "embedding-checkpoints").glob("*.json")
              if json.loads(p.read_text(encoding="utf-8"))["chunks_sha256"] == durability._sha256_file(paper.chunks)]
    return path


def test_a_marker_earlier_versions_recovered_by_ids_alone_does_not_count(paper):
    paper.set_texts("one", "two")
    paper.embed()
    paper.set_texts("new one", "two")
    rows = json.loads(next((paper.root / "embedding-checkpoints").glob("*.json")).read_text(encoding="utf-8"))
    path = durability._checkpoint_path(paper.chunks, "sandbox", PAPER)
    path.write_text(json.dumps({**rows, "chunks_sha256": durability._sha256_file(paper.chunks),
                                "source": "SQLITE_EXACT_MEMBER_RECOVERY"}), encoding="utf-8")
    assert paper.status() != "READY" and not paper.complete()


def test_such_a_marker_counts_when_the_stored_texts_agree(paper):
    paper.set_texts("one", "two")
    paper.embed()
    path = marker(paper)
    path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")),
                                "source": "SQLITE_EXACT_MEMBER_RECOVERY"}), encoding="utf-8")
    assert paper.status() == "READY" and paper.complete()


def test_a_lost_marker_is_recovered_only_for_the_same_text(paper):
    paper.set_texts("one", "two")
    paper.embed()
    marker(paper).unlink()
    assert durability.recover_embedding_checkpoint(paper.chunks)["status"] == "READY"
    paper.set_texts("one", "two changed")
    assert durability.recover_embedding_checkpoint(paper.chunks)["status"] != "READY"


def test_a_marker_of_text_whose_vectors_were_replaced_does_not_count(paper):
    paper.set_texts("one", "two")
    paper.embed()
    paper.set_texts("new one", "new two")
    paper.embed()
    paper.set_texts("one", "two")
    assert paper.status() != "READY" and not paper.complete()
    paper.embed()
    assert paper.complete() and paper.stored() == dict(zip(ids(1, 2), ["one", "two"]))


def test_a_finished_paper_still_counts_after_its_store_was_set_aside(paper):
    """The store is set aside when its index files are damaged; the paper is then searched by its own text."""
    paper.set_texts("one", "two")
    paper.embed()
    for path in (paper.root / "chroma").glob("chroma.sqlite3"):
        collection, _ = embed_step._open_collection("sandbox")
        collection.delete(where={"paper_id": PAPER})
    assert paper.status() == "READY"
