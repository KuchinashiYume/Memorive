import pytest
from importlib import import_module
from memorive.platform.language import source_preservation


def test_source_detection_error_is_not_reported_as_generated_content(monkeypatch):
    distill = import_module("memorive.documents.card_distillation.distill")
    problem = source_preservation.SourceLanguageDriftError("detector failed")
    def fail(text):
        raise problem

    monkeypatch.setattr(source_preservation, "detect_source_language", fail)
    quote = "We observed 12 percent in the second sample."
    row = {"value": 12, "unit": "percent", "metric": "rate", "quote": quote, "chunk_id": "P#c1",
           "sample": "sample/control: A | phase/time: day 1 | subprocess: growth | comparator: B",
           "stat": "stat_type: average | n: 1 | significance: unknown"}
    with pytest.raises(source_preservation.SourceLanguageDriftError) as caught:
        distill._validate_key_data({"key_data": [row]}, {"P#c1": quote}, "P", "en")
    assert caught.value is problem
