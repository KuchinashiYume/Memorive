"""Imported AI conversations kept in files (sessions/archive/files.py, DATA_FILES.md).

Each write of the archive writes library/sessions/ before it commits; the database can be made again from the files
alone, a crash between the two is caught up at the next start, and what an earlier version wrote only to the
database is exported once.
"""
from __future__ import annotations

from contextlib import closing
import json
import sqlite3
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
for candidate in (ROOT / "source", ROOT / "product" / "desktop"):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from tests.test_browser_capture_successor_repair import _conversation, _library  # noqa: E402
from memorive.platform.records.lines import read_lines  # noqa: E402
from memorive.sessions.archive import BrowserLibraryImporter, SessionArchive  # noqa: E402
from memorive.sessions.archive import files as session_files  # noqa: E402

TABLES = ("conversations", "messages", "revisions", "sync_runs", "sync_run_items", "capture_aliases")


def _batch(messages, updated_at="2026-08-28T08:00:00Z"):
    payload = _library(_conversation(capture_method="BROWSER_COMPANION_BACKGROUND_TAB_V4", messages=messages, updated_at=updated_at))
    return BrowserLibraryImporter.parse_payload(payload, raw_bytes=json.dumps(payload).encode("utf-8"))


FIRST = [{"role": "user", "content": "How do I run Kimi k3 locally?"}, {"role": "assistant", "content": "Use the 4-bit weights."}]
LONGER = FIRST + [{"role": "user", "content": "And on two GPUs?"}, {"role": "assistant", "content": "Split the layers."}]


def _archive(tmp_path, files=True):
    return SessionArchive(tmp_path / "state" / "archive.sqlite3", tmp_path / "state" / "snapshots",
                          tmp_path / "data" / "library" / "sessions" if files else None)


def _rows(path):
    with closing(sqlite3.connect(path)) as db:
        return {t: sorted(map(tuple, db.execute(f"SELECT * FROM {t}"))) for t in TABLES}


def _folder(tmp_path):
    (found,) = [p for p in (tmp_path / "data" / "library" / "sessions").iterdir() if (p / "session.json").is_file()]
    return found


def test_an_import_writes_the_conversation_into_its_own_folder(tmp_path):
    archive = _archive(tmp_path)
    try:
        archive.ingest(_batch(FIRST))
        archive.ingest(_batch(LONGER, updated_at="2026-08-28T09:00:00Z"))
    finally:
        archive.close()

    folder = _folder(tmp_path)
    assert folder.name.startswith("[S-") and folder.name.endswith("] Kimi k3 本地部署")
    session = json.loads((folder / "session.json").read_text(encoding="utf-8"))
    assert session["provider"] == "kimi" and session["message_count"] == 4 and session["hidden"] == 0
    messages = read_lines(folder / "messages.jsonl").records
    assert [m["content"] for m in messages] == [m["content"] for m in LONGER]
    revisions = read_lines(folder / "revisions.jsonl").records
    assert [r["revision_id"] for r in revisions] == [1, 2] and session["last_revision"] == 2
    assert len(revisions[1]["normalized"]["messages"]) == 4
    (runs,) = (tmp_path / "data" / "library" / "sessions" / "runs").glob("*.jsonl")
    assert [r["items"][0]["item_status"] for r in read_lines(runs).records] == ["APPLIED", "APPLIED"]


def test_the_database_is_made_again_from_the_files_alone(tmp_path):
    archive = _archive(tmp_path)
    try:
        archive.ingest(_batch(FIRST))
        archive.ingest(_batch(LONGER, updated_at="2026-08-28T09:00:00Z"))
        receipt = archive.set_hidden([("kimi", "kimi-successor-repair-001")], hidden=True)
        assert receipt["changed_count"] == 1
    finally:
        archive.close()
    database = tmp_path / "state" / "archive.sqlite3"
    before = _rows(database)
    for path in database.parent.glob("archive.sqlite3*"):
        path.unlink()

    again = _archive(tmp_path)
    try:
        assert again.brought_up["restored"] == 3 and again.brought_up["problems"] == []  # one conversation, two imports
    finally:
        again.close()
    assert _rows(database) == before  # the hidden flag too


def test_a_write_whose_files_fail_leaves_the_database_and_the_files_as_they_were(tmp_path, monkeypatch):
    archive = _archive(tmp_path)
    try:
        archive.ingest(_batch(FIRST))
        folder = _folder(tmp_path)
        files_before = {p.name: p.read_bytes() for p in folder.iterdir()}
        rows_before = _rows(tmp_path / "state" / "archive.sqlite3")

        def full(path, record):
            raise OSError(28, "No space left on device")

        monkeypatch.setattr(session_files, "append", full)
        with pytest.raises(OSError):
            archive.ingest(_batch(LONGER, updated_at="2026-08-28T09:00:00Z"))
        assert {p.name: p.read_bytes() for p in folder.iterdir()} == files_before
        assert _rows(tmp_path / "state" / "archive.sqlite3") == rows_before
    finally:
        archive.close()


def test_files_written_before_a_crash_bring_the_database_up_at_the_next_start(tmp_path, monkeypatch):
    from contextlib import nullcontext
    from memorive.sessions.archive import store

    archive = _archive(tmp_path)
    archive.ingest(_batch(FIRST))
    # The files are written, then the program stops before the commit: nothing is put back, nothing committed.
    monkeypatch.setattr(store, "undo_on_error", nullcontext)
    monkeypatch.setattr(archive, "_connection", _NoCommit(archive._connection))
    with pytest.raises(KeyboardInterrupt):
        archive.ingest(_batch(LONGER, updated_at="2026-08-28T09:00:00Z"))
    archive._connection._inner.close()
    monkeypatch.undo()
    assert len(read_lines(_folder(tmp_path) / "revisions.jsonl").records) == 2

    again = _archive(tmp_path)
    try:
        assert again.brought_up["restored"] == 2  # the conversation and the import
        assert again.get_session("kimi", "kimi-successor-repair-001")["message_count"] == 4
        assert len(again.get_messages("kimi", "kimi-successor-repair-001")) == 4
    finally:
        again.close()
    assert len(read_lines(_folder(tmp_path) / "revisions.jsonl").records) == 2  # nothing written twice


class _NoCommit:
    """The archive's connection, stopped where a crash after the files and before the commit would stop it."""

    def __init__(self, inner):
        self._inner = inner

    def commit(self):
        raise KeyboardInterrupt

    def rollback(self):
        pass  # the process is gone: nothing is rolled back either

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def __enter__(self):
        return self._inner.__enter__()

    def __exit__(self, *exc):
        return self._inner.__exit__(*exc)


def test_conversations_from_before_files_are_exported_once(tmp_path):
    old = _archive(tmp_path, files=False)
    try:
        old.ingest(_batch(FIRST))
        old.ingest(_batch(LONGER, updated_at="2026-08-28T09:00:00Z"))
    finally:
        old.close()
    before = _rows(tmp_path / "state" / "archive.sqlite3")

    first = _archive(tmp_path)
    first.close()
    written = sorted((p.name, p.read_bytes()) for p in (tmp_path / "data" / "library" / "sessions").rglob("*") if p.is_file())
    second = _archive(tmp_path)
    second.close()

    assert first.brought_up["exported"] == 3 and second.brought_up == {"restored": 0, "exported": 0, "problems": []}
    assert sorted((p.name, p.read_bytes()) for p in (tmp_path / "data" / "library" / "sessions").rglob("*") if p.is_file()) == written
    assert _rows(tmp_path / "state" / "archive.sqlite3") == before


def test_a_damaged_line_is_reported_and_the_rest_is_read(tmp_path):
    archive = _archive(tmp_path)
    try:
        archive.ingest(_batch(FIRST))
    finally:
        archive.close()
    messages = _folder(tmp_path) / "messages.jsonl"
    messages.write_bytes(messages.read_bytes() + b'{"id":"2","kind":"mess')
    database = tmp_path / "state" / "archive.sqlite3"
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("DELETE FROM messages")
        db.execute("UPDATE conversations SET message_count = 0")

    again = _archive(tmp_path)
    try:
        assert any(p.startswith("LINE_CUT_OFF") for p in again.brought_up["problems"])
        assert len(again.get_messages("kimi", "kimi-successor-repair-001")) == 2
    finally:
        again.close()
