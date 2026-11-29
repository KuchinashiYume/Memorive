"""Decision evidence for changes that can affect saved chunk identities and completion receipts."""
import json


from memorive.documents.processing import document_chunk_chunk as chunking
from memorive.documents.processing import document_clean_clean as cleaning
from memorive.documents.workflow.executor import CorePipelineExecutor
from memorive.platform.naming import folder_name
from tests.modules.document_processing.test_vectors_of_changed_text import PAPER


def test_chunk_preserves_the_body_immediately_after_a_markdown_heading(tmp_path, monkeypatch, record_property):
    folder = tmp_path / folder_name(PAPER, "Title")
    folder.mkdir()
    monkeypatch.setattr(cleaning, "library_root", lambda target: tmp_path)
    monkeypatch.setattr(chunking, "library_root", lambda target: tmp_path)
    raw = folder / "Raw.md"
    raw.write_text("---\npaper_id: " + PAPER + "\ntitle: Title\ndata_ownership: self\n---\n"
                   "## Results\nThe measured score is 72.\n\n## Discussion\n\nThe control score is 61.", "utf8")
    clean = cleaning.clean(raw)
    assert "The measured score is 72." in clean.read_text("utf8")
    # This is the saved row from the previous chunking rule for the same CleanMD.
    legacy_text = "The control score is 61."
    from memorive.platform.naming import file_name
    saved = folder / file_name("Chunks", PAPER, "Title", "jsonl")
    legacy = {"paper_id": PAPER, "chunk_id": PAPER + "#c0001", "chunk_schema_version": "7",
              "section_path": "Discussion", "text": legacy_text}
    saved.write_text(json.dumps(legacy) + "\n", encoding="utf8")
    executor = object.__new__(CorePipelineExecutor)
    assert executor._load_chunks(folder, PAPER) == ([legacy], {PAPER + "#c0001": legacy_text})
    assert chunking.chunk(clean) == saved
    rows, by_id = executor._load_chunks(folder, PAPER)
    assert by_id[PAPER + "#c0001"] == legacy_text
    assert by_id[PAPER + "#c0002"] == "The measured score is 72."
    observed = [(row["section_path"], row["text"]) for row in rows]
    record_property("saved_sections_and_text", json.dumps(observed))
    assert observed == [("Results", "The measured score is 72."), ("Discussion", "The control score is 61.")]
    assert {row["chunk_schema_version"] for row in rows} == {"8"}


def test_adjacent_headings_preserve_old_wrapped_paragraph_anchor(tmp_path, monkeypatch):
    folder = tmp_path / folder_name(PAPER, "Title")
    folder.mkdir()
    monkeypatch.setattr(chunking, "library_root", lambda target: tmp_path)
    clean = folder / "clean.md"
    clean.write_text(
        "---\npaper_id: " + PAPER + "\ntitle: Title\n---\n"
        "## Results\n\n甲\n\n## Results\n## Discussion\n新增。\n\n乙\n", encoding="utf8")
    chunking.chunk(clean)
    rows, by_id = object.__new__(CorePipelineExecutor)._load_chunks(folder, PAPER)
    assert by_id[PAPER + "#c0001"] == "甲乙"
    assert [(row["section_path"], row["text"]) for row in rows if row["text"] == "新增。"] == [
        ("Discussion", "新增。")]


def test_body_literal_hash_lines_survive_recovery(tmp_path, monkeypatch):
    folder = tmp_path / folder_name(PAPER, "Title")
    folder.mkdir()
    monkeypatch.setattr(chunking, "library_root", lambda target: tmp_path)
    clean = folder / "clean.md"
    clean.write_text("---\npaper_id: " + PAPER + "\ntitle: Title\n---\n"
                     "## Results\n#sample-tag\nmeasured 72\n~~~text\n# literal heading\n~~~\n",
                     encoding="utf8")
    rows = [json.loads(line) for line in chunking.chunk(clean).read_text("utf8").splitlines()]
    assert [r["text"] for r in rows] == ["#sample-tag\nmeasured 72\n~~~text\n# literal heading\n~~~"]
