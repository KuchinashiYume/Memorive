"""The card ownership fields and their cited file digest must come from one version."""
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import pytest
from memorive.documents.workflow.executor import CorePipelineExecutor
from memorive.research import retrieval
from memorive.research.retrieval import document_context


@pytest.mark.parametrize("mode", ["vector","sidecar","missing","malformed"])
def test_context_uses_a_matching_card_body_and_binding(tmp_path, monkeypatch, mode):
    path = tmp_path / "card.md"
    original = b"---\npaper_id: sample\ndata_ownership: self\n---\nfirst body\n"
    later = b"---\npaper_id: sample\ndata_ownership: external\n---\nlater body\n"
    if mode != "missing":
        path.write_bytes(b"old card without frontmatter" if mode == "malformed" else original)
    reads, consumer, started, models = [], [], [], []
    original_read = Path.read_bytes
    def replace_after_read(current):
        payload = original_read(current)
        if current == path:
            reads.append(payload)
            if len(reads) == 1:
                path.write_bytes(later)
        return payload
    monkeypatch.setattr(Path, "read_bytes", replace_after_read)
    class Captured(Exception):
        pass
    class MissingVector(Exception):
        pass
    MissingVector.__module__ = "chromadb.synthetic"
    def retrieve(*args, **kwargs):
        if mode == "sidecar":
            raise MissingVector("error loading HNSW index")
        return ()
    def capture(card):
        consumer.append((card["data_ownership"],card["ownership_basis_ref"],card["ownership_assertion_ref"]))
        raise Captured()
    monkeypatch.setattr(retrieval,"understand_query",lambda question: SimpleNamespace(strategy=None))
    monkeypatch.setattr(retrieval,"retrieve_candidates",retrieve)
    monkeypatch.setattr(document_context,"document_candidates",lambda candidates,rows,card:capture(card))
    monkeypatch.setattr(document_context,"document_candidates_from_sidecar",lambda rows,card,paper:capture(card))
    run = SimpleNamespace(node_ids=[],completed=set(),stage_root=tmp_path,folder=tmp_path,paper_id="sample",
                          card_path=path,question="example",start=started.append)
    executor = CorePipelineExecutor.__new__(CorePipelineExecutor)
    monkeypatch.setattr(executor,"_load_chunks",lambda folder,paper:([],{}))
    if mode in ("missing","malformed"):
        with pytest.raises(RuntimeError,match="Core_CONTEXT_CARD_UNREADABLE"):
            executor._build_context_pack(run)
        assert not consumer
    else:
        with pytest.raises(Captured):
            executor._build_context_pack(run)
        digest = sha256(original).hexdigest()
        assert consumer == [("self","card-sha256:"+digest,"OS-CARD-"+digest[:24])]
        assert reads == [original] and original_read(path) == later
    assert started == ["06_CONTEXT_PACK"] and not (tmp_path / "06_context_pack.pkl").exists()
