"""Reading a validated ledger needs only its record IDs to detect physical duplicates."""
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from memorive.platform.ledger import store as ledger
from memorive.platform.ledger.schema import canonical_json
from tests.modules.run_ledger.common import attempt_record, paper_outcome


class FixedClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return datetime(2026, 6, 1, 12, tzinfo=timezone.utc).astimezone(tz)


@pytest.mark.parametrize("kind", ["empty", "filtered", "duplicate", "conflict", "bad json", "bad utf8", "truncated", "old"])
def test_reads_return_the_same_rows_or_the_full_corruption_evidence(tmp_path, monkeypatch, record_property, kind):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(ledger, "datetime", FixedClock)
    root = Path("data")
    root.mkdir()
    a = attempt_record(paper_id="資料")
    a["extra"] = {"captions": ["観察", "Å"], "older_field": True}
    old = dict(a, schema_version="1.0")
    old.pop("record_type")
    b = paper_outcome()
    first = root / "2026.jsonl"
    second = root / "2027.jsonl"
    def encoded(r):
        return (canonical_json(r) + "\n").encode()
    if kind != "empty":
        first.write_bytes(encoded(old if kind == "old" else a))
        second.write_bytes({"filtered": encoded(b), "duplicate": encoded(a), "conflict": encoded(dict(a, paper_id="different")),
                            "bad json": b"{oops}\n", "bad utf8": b"\xff\n", "truncated": b"{",
                            "old": encoded(b)}[kind])
    original = {p.name: p.read_bytes() for p in root.iterdir()}
    seen = []
    def count(value):
        seen.append(value["record_id"])
        return canonical_json(value)
    monkeypatch.setattr(ledger, "canonical_json", count)
    reader = ledger.LedgerStore(root)
    def observe(operation):
        try:
            return {"rows": operation()}
        except ledger.CorruptLedgerError as error:
            return {"error": type(error).__name__, "message": str(error), "path": str(error.ledger_path),
                    "evidence": error.evidence_path.read_bytes().hex()}
    observation = [observe(reader.read_records), observe(lambda: reader.read_records(ledger_type="publication")),
                   observe(lambda: reader.view("attempt", include_history=True))]
    assert {p.name: p.read_bytes() for p in root.glob("*.jsonl")} == original
    if kind in {"old", "filtered", "empty"}:
        expected = [] if kind == "empty" else [old if kind == "old" else a, b]
        assert observation == [{"rows": expected}, {"rows": []}, {"rows": expected[:1]}]
        assert not reader.corruption_evidence_root.exists()
    else:
        assert all("evidence" in item for item in observation)
        assert len(list(reader.corruption_evidence_root.iterdir())) == 1
    record_property("full_result", json.dumps({"observation": observation, "files":
                    {name: data.hex() for name, data in original.items()}}, ensure_ascii=True, sort_keys=True))
    record_property("record_serializations", len(seen))
    assert not seen
