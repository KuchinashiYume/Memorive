"""A chunk may contain literal Unicode separators when used for card creation and review."""
import importlib
import json

import pytest

from memorive.documents.card_review import mechanical, transcription
from tests.modules.evidence_review.test_transcription_batch import _batch_response


@pytest.mark.parametrize("entry", ["distill", "mechanical", "verification"])
def test_card_anchors_and_review_use_whole_json_records(tmp_path, monkeypatch, entry):
    monkeypatch.setenv("MEMORIVE_EVIDENCE_REVIEW_REPORT_DIR", str(tmp_path / "reports"))
    monkeypatch.setattr(transcription, "_verify_slot", lambda: ("synthetic", "reviewer"))
    card = tmp_path / "[Card][Paper] Title.md"
    card.write_text("---\nsource_anchor:\n  paper_id: Paper\n  by_field:\n    method:\n    - chunk_id: c1\n"
                    "      quote: null\nmethod:\n- Reported value\ndata_ownership: self\ndistill_model: different\n---\nCard.", "utf8")
    text = "Reported value\u0085in\u2028the\u2029trial."
    rows = [dict(paper_id="Paper", chunk_id="c1", data_ownership="self", text=text)]
    chunks = tmp_path / "[Chunks][Paper] Title.jsonl"
    raw = ("\n" + json.dumps(rows[0], ensure_ascii=False) + "\r\n").encode()
    chunks.write_bytes(raw)
    if entry == "distill":
        module = importlib.import_module("memorive.documents.card_distillation.distill")
        assert module._read_chunks(chunks, "Paper", "self") == (rows, "self")
    elif entry == "mechanical":
        result = mechanical.mechanical_check(card)
        assert result.ok and result.checked == result.resolved == 1 and not result.problems
    else:
        calls = []
        def answer(prompt):
            calls.append(prompt)
            return _batch_response(["by_field.method"])
        report = transcription.transcription_verify(card, call_verify=answer)
        # The anchor without a quote is listed as a warning, nothing else.
        assert report.verdict == "PASS" and report.checked_locations == ["by_field.method"]
        assert [(p.kind, p.severity) for p in report.problems] == [("quote_gap", "warn")]
        assert len(calls) == 2 and all(text in prompt for prompt in calls)
    assert chunks.read_bytes() == raw
