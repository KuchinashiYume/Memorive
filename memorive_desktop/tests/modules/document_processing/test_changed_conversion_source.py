"""A source replaced during conversion goes through the pipeline's normal failure result."""
from types import SimpleNamespace

import pytest

from memorive.documents.processing import config, document_convert_convert, run_document_processing
from memorive.documents.processing.types import ConvertReport


@pytest.mark.parametrize("keep_source", [False, True])
def test_source_changed_after_conversion_stops_before_rawmd(tmp_path, monkeypatch, keep_source):
    source = tmp_path / "input.md"
    source.write_text("first text", encoding="utf-8")
    monkeypatch.setattr(config, "SANDBOX_ROOT", tmp_path / "sandbox")
    calls = []

    def convert_and_replace(raw):
        text = raw.path.read_text(encoding="utf-8")
        calls.append(text)
        replacement = tmp_path / "replacement.md"
        replacement.write_text("other text", encoding="utf-8")
        replacement.replace(raw.path)
        return text, ConvertReport(engine="stand-in", pages_total=1)

    monkeypatch.setattr(document_convert_convert, "get_engine", lambda name: SimpleNamespace(convert=convert_and_replace))
    result = run_document_processing(source, data_ownership="self", doc_type="note", paper_id="Sample",
                                     title="Changed source", source_is_kept=keep_source)
    assert calls == ["first text"]
    assert (result.status, result.stopped_at, result.error_type) == (
        "failed", "DocumentIngest/DocumentConvert", "DocumentProcessingError")
    assert "hash" in result.error_message
    assert result.rawmd_path is None
    assert [p.read_bytes() for p in config.library_root().rglob("*") if p.is_file()] == [b"other text"]
    assert not (config.root_for() / "paper_id_registry.yaml").exists()
