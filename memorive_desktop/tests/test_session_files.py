"""Imported AI conversations kept in files (sessions/archive/files.py, DATA_FILES.md).

Each write of the archive writes library/sessions/ before it commits; the database can be made again from the files
alone, a crash between the two is caught up at the next start, and what an earlier version wrote only to the
database is exported once.
"""
from __future__ import annotations

from contextlib import closing
import json
import os
import sqlite3
import subprocess
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
for candidate in (ROOT / "source", ROOT / "product" / "desktop"):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from tests.test_browser_capture_successor_repair import _conversation, _library  # noqa: E402
from memorive.platform.records.authors import VERSION  # noqa: E402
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
    # The fields every line record has (DATA_FILES.md): the program wrote them, at the time of the import.
    assert (revisions[1]["schema"], revisions[1]["by"], revisions[1]["at"]) == (1, {"as": "program", "who": "memo", "version": VERSION},
                                                                                revisions[1]["recorded_at"])
    assert all(m["at"] == session["last_seen_at"] for m in messages)
    (runs,) = (tmp_path / "data" / "library" / "sessions" / "runs").glob("*.jsonl")
    lines = read_lines(runs).records
    assert [r["items"][0]["item_status"] for r in lines] == ["APPLIED", "APPLIED"]
    assert all(r["at"] == r["imported_at"] and runs.name == r["at"][:7] + ".jsonl" for r in lines)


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


CRASH_AFTER_THE_FILES = """
import json, os, sys
from pathlib import Path
from memorive.sessions.archive import BrowserLibraryImporter, SessionArchive
from memorive.sessions.archive import files

state, library, payload_file = (Path(p) for p in sys.argv[1:4])
real = files.SessionFiles.write_changed

def then_the_process_dies(self, *args, **kwargs):
    real(self, *args, **kwargs)
    os._exit(9)  # the files are written; the commit never comes

files.SessionFiles.write_changed = then_the_process_dies
payload = json.loads(payload_file.read_text(encoding="utf-8"))
archive = SessionArchive(state / "archive.sqlite3", state / "snapshots", library)
archive.ingest(BrowserLibraryImporter.parse_payload(payload, raw_bytes=payload_file.read_bytes()))
"""


def test_files_written_before_a_crash_bring_the_database_up_at_the_next_start(tmp_path):
    archive = _archive(tmp_path)
    try:
        archive.ingest(_batch(FIRST))
    finally:
        archive.close()
    payload = _library(_conversation(capture_method="BROWSER_COMPANION_BACKGROUND_TAB_V4", messages=LONGER,
                                     updated_at="2026-08-28T09:00:00Z"))
    (tmp_path / "payload.json").write_text(json.dumps(payload), encoding="utf-8")
    child = subprocess.run([sys.executable, "-c", CRASH_AFTER_THE_FILES, str(tmp_path / "state"),
                            str(tmp_path / "data" / "library" / "sessions"), str(tmp_path / "payload.json")],
                           cwd=ROOT, env=dict(os.environ, PYTHONPATH=os.pathsep.join([str(ROOT / "source"), str(ROOT / "product" / "desktop")])),
                           capture_output=True, text=True, timeout=120)
    assert child.returncode == 9, child.stderr
    assert len(read_lines(_folder(tmp_path) / "revisions.jsonl").records) == 2  # the new version is in the file

    again = _archive(tmp_path)
    try:
        assert again.brought_up["restored"] == 2  # the conversation and the second import
        assert again.get_session("kimi", "kimi-successor-repair-001")["message_count"] == 4
        assert len(again.get_messages("kimi", "kimi-successor-repair-001")) == 4
    finally:
        again.close()
    assert len(read_lines(_folder(tmp_path) / "revisions.jsonl").records) == 2  # nothing written twice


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

    assert first.brought_up["exported"] == 3 and second.brought_up == {"restored": 0, "repaired": 0, "exported": 0, "problems": []}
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


def _titled(title, messages=FIRST, updated_at="2026-08-28T08:00:00Z"):
    conversation = _conversation(capture_method="BROWSER_COMPANION_BACKGROUND_TAB_V4", messages=messages, updated_at=updated_at)
    conversation["title"] = title
    payload = _library(conversation)
    return BrowserLibraryImporter.parse_payload(payload, raw_bytes=json.dumps(payload).encode("utf-8"))


def test_a_title_windows_would_change_gives_a_folder_that_is_found_again(tmp_path):
    archive = _archive(tmp_path)
    try:
        archive.ingest(_titled("Notes on v2.\x08 "))
    finally:
        archive.close()
    (folder,) = [p for p in (tmp_path / "data" / "library" / "sessions").iterdir() if p.name != "runs"]
    assert folder.name.endswith("] Notes on v2")  # no dot, space or control character at the end

    again = _archive(tmp_path)
    again.close()
    assert again.brought_up["exported"] == 0 and again.brought_up["restored"] == 0
    assert len([p for p in (tmp_path / "data" / "library" / "sessions").iterdir() if p.name != "runs"]) == 1


HALF_WRITTEN = """
import json, os, sys
from pathlib import Path
from memorive.sessions.archive import BrowserLibraryImporter, SessionArchive
from memorive.sessions.archive import files

state, library, payload_file = (Path(p) for p in sys.argv[1:4])
real = files.write_atomic

def until_session_json(path, data, **kwargs):
    if Path(path).name == "session.json":
        os._exit(9)  # the versions and the messages are written, session.json and the commit never come
    return real(path, data, **kwargs)

files.write_atomic = until_session_json
payload = json.loads(payload_file.read_text(encoding="utf-8"))
archive = SessionArchive(state / "archive.sqlite3", state / "snapshots", library)
archive.ingest(BrowserLibraryImporter.parse_payload(payload, raw_bytes=payload_file.read_bytes()))
"""


def test_a_conversation_a_crash_left_half_written_gets_its_files_again_from_the_database(tmp_path):
    archive = _archive(tmp_path)
    try:
        archive.ingest(_batch(FIRST))
    finally:
        archive.close()
    before = _rows(tmp_path / "state" / "archive.sqlite3")
    payload = _library(_conversation(capture_method="BROWSER_COMPANION_BACKGROUND_TAB_V4", messages=LONGER,
                                     updated_at="2026-08-28T09:00:00Z"))
    (tmp_path / "payload.json").write_text(json.dumps(payload), encoding="utf-8")
    child = subprocess.run([sys.executable, "-c", HALF_WRITTEN, str(tmp_path / "state"),
                            str(tmp_path / "data" / "library" / "sessions"), str(tmp_path / "payload.json")],
                           cwd=ROOT, env=dict(os.environ, PYTHONPATH=os.pathsep.join([str(ROOT / "source"), str(ROOT / "product" / "desktop")])),
                           capture_output=True, text=True, timeout=120)
    assert child.returncode == 9, child.stderr
    folder = _folder(tmp_path)
    assert len(read_lines(folder / "messages.jsonl").records) == 4  # the half: new messages, the old session.json

    again = _archive(tmp_path)
    try:
        assert again.brought_up["repaired"] == 1 and again.brought_up["restored"] == 0
        again.ingest(_batch(LONGER, updated_at="2026-08-28T09:00:00Z"))  # the import, done again
    finally:
        again.close()
    assert _rows(tmp_path / "state" / "archive.sqlite3")["messages"] != before["messages"]
    revision_ids = [r["revision_id"] for r in read_lines(folder / "revisions.jsonl").records]
    assert revision_ids == sorted(set(revision_ids)) == [1, 2]  # the version the crash left was taken out first
    third = _archive(tmp_path)
    third.close()
    assert third.brought_up["repaired"] == third.brought_up["restored"] == 0


def test_an_export_writes_each_file_whole(tmp_path, monkeypatch):
    old = _archive(tmp_path, files=False)
    try:
        old.ingest(_batch(FIRST))
        old.ingest(_batch(LONGER, updated_at="2026-08-28T09:00:00Z"))
    finally:
        old.close()

    def no_appends(path, record):
        raise AssertionError("appended line by line: " + str(path))

    monkeypatch.setattr(session_files, "append", no_appends)  # an export of a long history must not reread its file per line
    archive = _archive(tmp_path)
    archive.close()
    assert archive.brought_up["exported"] == 3
    assert len(read_lines(_folder(tmp_path) / "revisions.jsonl").records) == 2


def test_a_session_json_that_cannot_be_read_makes_no_second_folder(tmp_path):
    archive = _archive(tmp_path)
    try:
        archive.ingest(_batch(FIRST))
    finally:
        archive.close()
    (_folder(tmp_path) / "session.json").write_text("{held by another program", encoding="utf-8")

    again = _archive(tmp_path)
    again.close()
    assert any(p.startswith("SESSION_FILE_INVALID:") for p in again.brought_up["problems"])
    assert again.brought_up["exported"] == 0
    assert len([p for p in (tmp_path / "data" / "library" / "sessions").iterdir() if p.name != "runs"]) == 1


def test_content_that_cannot_be_taken_is_reported_and_the_archive_opens(tmp_path):
    archive = _archive(tmp_path)
    try:
        archive.ingest(_batch(FIRST))
    finally:
        archive.close()
    folder = _folder(tmp_path)
    messages = folder / "messages.jsonl"
    first_line = messages.read_bytes().split(b"\n")[0]
    messages.write_bytes(messages.read_bytes() + first_line + b"\n")  # the same message twice
    database = tmp_path / "state" / "archive.sqlite3"
    for path in database.parent.glob("archive.sqlite3*"):
        path.unlink()

    again = _archive(tmp_path)
    try:
        assert any(p.startswith("SESSION_NOT_TAKEN:") or p.startswith("SESSION_FILES_NOT_WHOLE:")
                   for p in again.brought_up["problems"])
    finally:
        again.close()


def test_a_version_missing_below_the_last_one_is_reported_when_the_database_is_made_again(tmp_path):
    archive = _archive(tmp_path)
    try:
        archive.ingest(_batch(FIRST))
        archive.ingest(_batch(LONGER, updated_at="2026-08-28T09:00:00Z"))
    finally:
        archive.close()
    revisions = _folder(tmp_path) / "revisions.jsonl"
    lines = revisions.read_bytes().splitlines(keepends=True)
    revisions.write_bytes(b"".join(lines[1:]))  # version 1 taken out by hand; version 2, the last, is still there
    for path in (tmp_path / "state").glob("archive.sqlite3*"):
        path.unlink()

    again = _archive(tmp_path)
    try:
        assert any(p.startswith("SESSION_FILES_NOT_WHOLE:") for p in again.brought_up["problems"])
    finally:
        again.close()
    assert revisions.read_bytes() == b"".join(lines[1:])  # the files are left as they are


CRASH_AFTER_THE_FIRST_SESSION = r"""
import json, os, sys
from pathlib import Path
from memorive.sessions.archive import BrowserLibraryImporter, SessionArchive
from memorive.sessions.archive import files

state, library, payload_file = (Path(a) for a in sys.argv[1:4])
real = files.SessionFiles.write_session

def then_the_process_dies(self, *args, **kwargs):
    real(self, *args, **kwargs)
    os._exit(9)  # the first conversation's files are written; the second's and the commit never come

files.SessionFiles.write_session = then_the_process_dies
payload = json.loads(payload_file.read_text(encoding="utf-8"))
archive = SessionArchive(state / "archive.sqlite3", state / "snapshots", library)
archive.ingest(BrowserLibraryImporter.parse_payload(payload, raw_bytes=payload_file.read_bytes()))
"""


def test_an_import_of_two_conversations_cut_off_halfway_is_taken_as_none(tmp_path):
    first = _conversation(capture_method="BROWSER_COMPANION_BACKGROUND_TAB_V4", messages=FIRST)
    second = dict(_conversation(capture_method="BROWSER_COMPANION_BACKGROUND_TAB_V4", messages=LONGER),
                  provider_session_id="kimi-successor-repair-002", title="Kimi 第二段",
                  source_url="https://www.kimi.com/chat/kimi-successor-repair-002")
    payload = dict(_library(first), conversations=[first, second], enumerated_count=2, captured_count=2)
    (tmp_path / "payload.json").write_text(json.dumps(payload), encoding="utf-8")
    child = subprocess.run([sys.executable, "-c", CRASH_AFTER_THE_FIRST_SESSION, str(tmp_path / "state"),
                            str(tmp_path / "data" / "library" / "sessions"), str(tmp_path / "payload.json")],
                           cwd=ROOT, env=dict(os.environ, PYTHONPATH=os.pathsep.join([str(ROOT / "source"), str(ROOT / "product" / "desktop")])),
                           capture_output=True, text=True, timeout=120)
    assert child.returncode == 9, child.stderr

    again = _archive(tmp_path)
    try:
        assert again.brought_up["restored"] == 0 and again.brought_up["problems"] == []
        with pytest.raises(KeyError):
            again.get_session("kimi", "kimi-successor-repair-001")
        again.ingest(BrowserLibraryImporter.parse_payload(payload, raw_bytes=json.dumps(payload).encode("utf-8")))
        assert {again.get_session("kimi", f"kimi-successor-repair-00{n}")["message_count"] for n in (1, 2)} == {2, 4}
    finally:
        again.close()
    for folder in (p for p in (tmp_path / "data" / "library" / "sessions").iterdir() if (p / "revisions.jsonl").is_file()):
        assert [r["revision_id"] for r in read_lines(folder / "revisions.jsonl").records] in ([1], [2])  # one version each
