"""The card ownership fields and their cited file digest must come from one version."""
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import pytest
from memorive.documents.workflow.executor import CorePipelineExecutor
from memorive.research import retrieval
from memorive.research.retrieval import document_context


@pytest.mark.parametrize("mode", ["vector","source","sidecar","missing","malformed","inactive"])
def test_context_uses_a_matching_card_body_and_binding(tmp_path, monkeypatch, mode):
    path = tmp_path / "card.md"
    original = b"---\npaper_id: sample\ndata_ownership: self\nreview_status: active\n---\nfirst body\n"
    later = b"---\npaper_id: sample\ndata_ownership: external\n---\nlater body\n"
    if mode == "inactive":
        original = original.replace(b"active", b"pending")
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
        assert mode != "source"
        if mode == "sidecar":
            raise MissingVector("error loading HNSW index")
        return ()
    def capture(card):
        consumer.append((card["data_ownership"],card["ownership_basis_ref"],card["ownership_assertion_ref"]))
        raise Captured()
    monkeypatch.setattr(retrieval,"understand_query",lambda question: SimpleNamespace(strategy=None))
    monkeypatch.setattr(retrieval,"retrieve_candidates",retrieve)
    monkeypatch.setattr(document_context,"document_candidates",lambda candidates,rows,card:capture(card))
    def from_sidecar(rows, card, paper, *, hnsw_fallback=False):
        assert hnsw_fallback == (mode == "sidecar")
        capture(card)
    monkeypatch.setattr(document_context, "document_candidates_from_sidecar", from_sidecar)
    run = SimpleNamespace(node_ids=[],completed=set(),stage_root=tmp_path,folder=tmp_path,paper_id="sample",
                          embedding={"enabled": mode != "source"}, bridge=SimpleNamespace(nodes={"06_CONTEXT_PACK": {}}),
                          card_path=path,question="example",start=started.append,
                          plan={"version": 1, "kind": "card_with_analysis"},question_origin="app",source_chunks_reason=None)
    executor = CorePipelineExecutor.__new__(CorePipelineExecutor)
    monkeypatch.setattr(executor,"_load_chunks",lambda folder,paper:([],{}))
    monkeypatch.setattr(executor, "prepare_vector_store", lambda: models.append("prepare"))
    if mode == "inactive":
        with pytest.raises(RuntimeError, match="Core_CONTEXT_CARD_NOT_ADMITTED"):
            executor._build_context_pack(run)
        assert not models
    elif mode in ("missing","malformed"):
        with pytest.raises(RuntimeError,match="Core_CONTEXT_CARD_UNREADABLE"):
            executor._build_context_pack(run)
        assert not consumer
    else:
        with pytest.raises(Captured):
            executor._build_context_pack(run)
        assert models == ([] if mode == "source" else ["prepare"])
        digest = sha256(original).hexdigest()
        assert consumer == [("self","card-sha256:"+digest,"OS-CARD-"+digest[:24])]
        assert reads == [original] and original_read(path) == later
    assert started == ["06_CONTEXT_PACK"] and not (tmp_path / "06_context_pack.pkl").exists()


@pytest.mark.parametrize("damage", ["empty", "duplicate", "foreign", "blank", "hash"])
def test_source_candidates_reject_missing_or_damaged_chunks(damage):
    card = document_context.bind_document_card({"paper_id": "P", "data_ownership": "self"}, "P", "a" * 64)
    row = dict(paper_id="P", chunk_id="P#c0001", text="Source.", data_ownership="self", ownership_revision=1)
    rows = {"empty": [], "duplicate": [row, row], "foreign": [dict(row, paper_id="Q")],
            "blank": [dict(row, text="  ")], "hash": [dict(row, chunk_hash="000000000000")]}
    with pytest.raises(ValueError, match="DOCUMENT_CONTEXT_SIDECAR"):
        document_context.document_candidates_from_sidecar(rows[damage], card, "P")


def test_small_source_pack_covers_sections_and_keeps_numeric_tables_with_captions():
    from memorive.research.retrieval.structured_context import build_structured_context_pack
    from memorive.research.retrieval.context_pack import validate_context_pack_binding

    card = document_context.bind_document_card({"paper_id": "P", "data_ownership": "self"}, "P", "a" * 64)
    rows = []

    def add(section, text, kind="paragraph"):
        rows.append(dict(paper_id="P", chunk_id=f"P#c{len(rows) + 1:04d}", text=text,
                         data_ownership="self", ownership_revision=1, section_path=section, block_type=kind))

    for i in range(40):
        add("Introduction", f"Background observation {i}. " * 12)
    add("方法", "在三个地点重复测量。")
    add("Results", "| A | 14.7% |", "table")
    add("Results", "表 7. 第一组。", "figure_caption")
    add("Results", "| B | 25.9% |", "table")
    add("Results", "Table 8. Second group.", "figure_caption")
    add("Limitations", "追跡期間は短い。")
    add("References", "[1] Other author, another study, 2022.", "bibliography")
    candidates = document_context.document_candidates_from_sidecar(rows, card, "P")
    pack = build_structured_context_pack(candidates, "Summarize.", retrieval_mode="single_paper_extraction",
                                         facets=(), card=card, chunks=rows, token_hard_limit=1100)
    validate_context_pack_binding(pack)
    members = [b.member_chunk_ids for b in pack.blocks]
    assert pack.truncated and pack.estimated_tokens <= 1100
    assert ("P#c0042", "P#c0043") in members and ("P#c0044", "P#c0045") in members
    assert ("P#c0041",) in members and ("P#c0046",) in members
    assert not any("P#c0047" in group for group in members)
