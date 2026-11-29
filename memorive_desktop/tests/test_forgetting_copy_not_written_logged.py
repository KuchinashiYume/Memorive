"""A copy kept aside that forgetting cannot write keeps what it held, and that is now in the runtime log.

Forgetting (research/workspace/store.py Store.forgetting) gives the database copies kept aside the rows
as it leaves them (_scrub_backups). A copy that opens but cannot be written (here: a read-only file)
keeps the old text; a start reports only copies too damaged to open, so this one used to leave no trace.
It is now one runtime-log entry naming the step and the kind of error, and a log that cannot be written
changes nothing of the forgetting. The store, its data files and the copies are the real ones
(tests/test_data_files_rebuild.py); only the file attribute of one copy is set by the test.
"""
from __future__ import annotations

import json
import os
import sqlite3
import stat

import memorive.platform.logs as logs
from memorive.research.workspace.file_kinds import data_files
from memorive.research.workspace.store import Store


def _store(root):
    return Store(root, files=data_files(root))


def _bodies(path):
    db = sqlite3.connect(path)
    try:
        return " ".join(row[0] for row in db.execute("SELECT body FROM objects WHERE kind IN ('memory','research_topic')"))
    finally:
        db.close()


def forget(data_root, *, read_only):
    """Forget two memories with one copy kept aside writable and the other as given; what that leaves."""
    root = data_root / "workspace" / "research_workspace"
    old = Store(root)
    old.put("memory", "mem_1", "default", {"text": "my secret plan " * 300, "active": True, "scope": "project", "project": "default"})
    old.put("research_topic", "default", "default", {"entries": [{"text": "the secret question"}]})
    store = _store(root)
    store.bring_up_to_files()
    backup = root / Store.BACKUP_NAME
    damaged = root / "research_workspace_v1.damaged-1.sqlite3"
    damaged.write_bytes(backup.read_bytes())
    if read_only:
        os.chmod(backup, stat.S_IREAD)
    try:
        with store.tx() as db:
            store.forgetting(db)
            store.put("memory", "mem_1", "default", {"text": "", "active": False, "scope": "project", "project": "default"}, db=db)
            store.put("research_topic", "default", "default", {"entries": [{"text": "more"}]}, db=db)
    finally:
        os.chmod(backup, stat.S_IREAD | stat.S_IWRITE)
    main = any(b"secret" in path.read_bytes() for path in root.glob("research_workspace_v1.sqlite3*"))
    return {
        "rows": (store.get("memory", "mem_1")["text"], store.get("research_topic", "default")["entries"]),
        "secret_in_workspace": main,
        "writable_copy": ("secret" in _bodies(damaged), "more" in _bodies(damaged)),
        "copy_as_given": ("secret" in _bodies(backup), "more" in _bodies(backup)),
        "problems": _store(root).bring_up_to_files()["problems"],
    }


def entries(folder):
    path = folder / "log.txt"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def test_a_copy_forgetting_cannot_write_keeps_its_text_and_is_logged(tmp_path, monkeypatch):
    monkeypatch.setenv("MEMORIVE_RUNTIME_LOG_LOG_DIR", str(tmp_path / "log"))
    written = forget(tmp_path / "written", read_only=False)
    assert written["copy_as_given"] == (False, True) and written["writable_copy"] == (False, True)
    assert not [e for e in entries(tmp_path / "log") if (e.get("context") or {}).get("step") == "scrub_backups"]

    kept = forget(tmp_path / "kept", read_only=True)
    assert kept["copy_as_given"] == (True, False)  # the read-only copy keeps what it held
    assert {k: v for k, v in kept.items() if k != "copy_as_given"} == {k: v for k, v in written.items() if k != "copy_as_given"}
    failed = [e for e in entries(tmp_path / "log") if (e.get("context") or {}).get("step") == "scrub_backups"]
    assert len(failed) == 1 and failed[0]["context"]["error"] == "OperationalError"
    text = json.dumps(failed[0], ensure_ascii=False)
    assert "secret" not in text and "sqlite3" not in text and "readonly" not in text  # no path, no message


def test_a_log_that_cannot_be_written_changes_nothing_of_the_forgetting(tmp_path, monkeypatch):
    monkeypatch.setenv("MEMORIVE_RUNTIME_LOG_LOG_DIR", str(tmp_path / "log"))
    expected = forget(tmp_path / "logged", read_only=True)

    def unwritable(*args, **kwargs):
        raise OSError("log.txt is locked")
    monkeypatch.setattr(logs, "log_error", unwritable)
    assert forget(tmp_path / "not-logged", read_only=True) == expected
