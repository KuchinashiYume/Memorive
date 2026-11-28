"""A paper moved whose copies cannot be merged afterwards is moved all the same, and the failure is in the log.

After a move (documents/storage/mover.py) the copies brought to one drive are merged into one file
again. When that fails the move stays done and the copies stay as they are; the failure used to
leave no trace. It is now one entry in the runtime log naming the step and the kind of error, and a
log that cannot be written changes nothing of the move either. The profile, the drive, the register
and the copying are the real ones (tests/test_storage_moves.py's Desk); only the merge is made to fail.
"""
from __future__ import annotations

import json

import memorive.platform.logs as logs
from tests.test_storage_moves import PAPER, WHOLE, Desk


def moved(desk):
    """What a move leaves: its state, the products where they are now, the register and when to look again."""
    state = desk.move()
    register = desk.storage.register()
    products = {job: (paper, "drive" if location == desk.location.id else location, size)
                for job, (paper, location, size) in register.products.items()}
    return state, desk.products(), products, register.papers, register.cleanups, dict(desk.mover._due)


def desk_in(tmp_path, name):
    (tmp_path / name).mkdir()
    return Desk(tmp_path / name)


def entries(folder):
    path = folder / "log.txt"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def test_a_merge_that_fails_after_a_move_is_logged_and_the_move_stays_done(tmp_path, monkeypatch):
    monkeypatch.setenv("MEMORIVE_RUNTIME_LOG_LOG_DIR", str(tmp_path / "log"))
    expected = moved(desk_in(tmp_path, "merged"))
    assert expected[0] is None and expected[1] == WHOLE

    desk = desk_in(tmp_path, "not-merged")
    merges = []

    def fail(sha256):
        merges.append(sha256)
        raise OSError("the drive went away")
    monkeypatch.setattr(desk.copies, "merge_originals", fail)
    assert moved(desk) == expected
    assert merges == [PAPER]
    failed = [e for e in entries(tmp_path / "log") if (e.get("context") or {}).get("step") == "merge_originals"]
    assert len(failed) == 1 and failed[0]["context"]["error"] == "OSError"
    assert "the drive went away" not in json.dumps(failed[0], ensure_ascii=False)  # only the kind of error


def test_a_log_that_cannot_be_written_changes_nothing_of_the_move(tmp_path, monkeypatch):
    monkeypatch.setenv("MEMORIVE_RUNTIME_LOG_LOG_DIR", str(tmp_path / "log"))
    expected = moved(desk_in(tmp_path, "merged"))
    desk = desk_in(tmp_path, "not-merged")
    monkeypatch.setattr(desk.copies, "merge_originals", lambda sha256: (_ for _ in ()).throw(OSError("away")))

    def unwritable(*args, **kwargs):
        raise OSError("log.txt is locked")
    monkeypatch.setattr(logs, "log_error", unwritable)
    assert moved(desk) == expected
