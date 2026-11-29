"""Verified-only retrieval excludes ambiguous admissions while returning other verified papers."""
import json

import pytest

from memorive.documents.card_states.machine import Trigger
from tests.test_candidate_retrieval_paths import card, ids, record, retrieve


@pytest.mark.parametrize("left,right,verified", [
    ("2025-01-01T00:00:00", "2025-01-01T02:00:00+01:00", False),
    ("2025-01-01T00:00:00Z", "2025-01-01T02:00:00", False),
    ("2025-01-01T00:00:00", "2025-01-01T02:00:00", True),
    ("2025-01-01T00:00:00Z", "2025-01-01T02:00:00+01:00", True),
    ("2025-01-01T00:00:00Z", "2025-01-01T02:00:00+02:00", False),
    ("unknown", "2025-01-01T02:00:00+02:00", False),
])
def test_mixed_clock_admission_does_not_abort_the_verified_search(tmp_path, monkeypatch, left, right, verified):
    directory = tmp_path / "logs"
    directory.mkdir()
    monkeypatch.setenv("MEMORIVE_KNOWLEDGE_ADMISSION_LOG_DIR", str(directory))
    monkeypatch.setenv("MEMORIVE_RUNTIME_LOG_LOG_DIR", str(tmp_path / "runtime"))
    monkeypatch.setenv("MEMORIVE_RETRIEVAL_RANK_MODE", "off")
    library = tmp_path / "library"
    library.mkdir()
    for pid in ("A", "B"):
        card(library, pid, [pid + "#c1"])
    verdict = Trigger.EVIDENCE_REVIEW_VERDICT.value
    rows = [dict(data_id="A", to="active", ts=left, trigger="MANUAL"),
            dict(data_id="A", to="active", ts=right, trigger=verdict),
            dict(data_id="B", to="active", ts=right if right != "unknown" else left, trigger=verdict)]
    path = directory / "KNOWLEDGE_ADMISSION_log_2025.jsonl"
    original = "".join(json.dumps(row) + "\n" for row in rows).encode()
    path.write_bytes(original)
    found = retrieve(library, [record("A#c1", "A", .1), record("B#c1", "B", .2)], require_verified=True)
    assert ids(found) == (["A#c1", "B#c1"] if verified else ["B#c1"])
    assert all(c.verified_by_evidence_review is True for c in found.candidates)
    assert path.read_bytes() == original
