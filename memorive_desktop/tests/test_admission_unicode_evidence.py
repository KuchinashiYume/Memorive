"""A reviewer may paste a line or paragraph separator into an admission reason."""
import json

import pytest

from memorive.documents.card_states import knowledge_admission_log as log
from memorive.documents.card_states.machine import Trigger, transition
from tests.test_candidate_retrieval_paths import card, ids, record, retrieve


@pytest.mark.parametrize("separator", ["\u0085", "\u2028", "\u2029", "\n"])
def test_written_admission_evidence_round_trips_into_verified_retrieval(tmp_path, monkeypatch, separator):
    monkeypatch.setenv("MEMORIVE_KNOWLEDGE_ADMISSION_LOG_DIR", str(tmp_path / "admission"))
    monkeypatch.setenv("MEMORIVE_RUNTIME_LOG_LOG_DIR", str(tmp_path / "events"))
    monkeypatch.setenv("MEMORIVE_RETRIEVAL_RANK_MODE", "off")
    library = tmp_path / "library"
    library.mkdir()
    card(library, "A", ["A#c1"], status="pending")
    path = next((library / "[A] title").iterdir())
    reason = "first" + separator + "second"
    transition(path, "active", trigger=Trigger.EVIDENCE_REVIEW_VERDICT, reason=reason)
    year_file, = (tmp_path / "admission").glob("*.jsonl")
    original = year_file.read_bytes()
    assert json.loads(original)["reason"] == reason
    result = retrieve(library, [record("A#c1", "A", .1)], require_verified=True)
    assert ids(result) == ["A#c1"]
    assert result.candidates[0].verified_by_evidence_review is True
    year = int(year_file.stem.rsplit("_", 1)[1])
    assert log.read_records(year) == [json.loads(original)]
    assert year_file.read_bytes() == original


@pytest.mark.parametrize("newline", [b"\r", b"\n", b"\r\n"])
def test_older_record_and_malformed_tail_remain_readable(tmp_path, monkeypatch, newline):
    monkeypatch.setenv("MEMORIVE_KNOWLEDGE_ADMISSION_LOG_DIR", str(tmp_path))
    path = tmp_path / "KNOWLEDGE_ADMISSION_log_2024.jsonl"
    first = {"data_id": "old", "reason": "evidence"}
    last = {"data_id": "other", "reason": "older row"}
    path.write_bytes(newline.join((json.dumps(first).encode(), b"", b"{oops", json.dumps(last).encode(), b"{")))
    assert log.read_records(2024) == [first, last]
    assert log.read_records(2023) == []
