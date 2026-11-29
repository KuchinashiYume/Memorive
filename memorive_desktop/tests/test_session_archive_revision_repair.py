"""Startup can reconstruct every indexed revision when a conversation's history file was damaged."""
import json

import pytest

from memorive.platform.records.lines import encode_line
from memorive.sessions.archive import SessionArchive
from tests.test_session_files import FIRST, LONGER, _archive, _batch, _folder, _rows


@pytest.mark.parametrize("damage", ["missing-first", "missing-last", "missing-file", "unfinished"])
def test_indexed_revisions_survive_repair_and_subsequent_database_rebuild(tmp_path, damage):
    with _archive(tmp_path) as archive:
        archive.ingest(_batch(FIRST))
        archive.ingest(_batch(LONGER, updated_at="2026-08-28T09:00:00Z"))
    folder = _folder(tmp_path)
    revisions = folder / "revisions.jsonl"
    canonical = revisions.read_bytes()
    first, last = canonical.splitlines(keepends=True)
    # A line that survived may carry fields from an older producer. Keep those bytes.
    if damage in {"missing-first", "unfinished"}:
        line = json.loads(last)
        line["by"]["version"] = "earlier-version"
        last = encode_line(line)
        canonical = first + last
    before = _rows(tmp_path / "state" / "archive.sqlite3")
    if damage == "missing-file":
        revisions.unlink()
    elif damage == "missing-last":
        revisions.write_bytes(first)
    else:
        revisions.write_bytes(last)
    if damage == "unfinished":
        (folder.parent / "import-unfinished.json").write_text(json.dumps({"kind": "session_import_unfinished",
            "sessions": [["kimi", "kimi-successor-repair-001"]], "runs": ["sync_interrupted"], "written": False}),
            encoding="utf-8")
    with _archive(tmp_path) as repaired:
        assert repaired.brought_up["repaired"] == 1
    assert revisions.read_bytes() == canonical
    with _archive(tmp_path) as again:
        assert again.brought_up == {"restored": 0, "repaired": 0, "exported": 0, "problems": []}
    rebuilt = tmp_path / "rebuilt.sqlite3"
    with SessionArchive(rebuilt, tmp_path / "rebuilt-snapshots", folder.parent) as archive:
        assert archive.brought_up["problems"] == []
    assert _rows(rebuilt) == before
