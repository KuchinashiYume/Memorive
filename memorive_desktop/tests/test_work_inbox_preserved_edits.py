"""Retries for an old filing must preserve each privately held editor version."""
import hashlib
import os
from pathlib import Path
from memorive.research.workspace.work_files import INBOX, empty_inbox


def test_retry_preserves_an_earlier_held_edit(tmp_path, monkeypatch):
    path = tmp_path / INBOX
    sha = hashlib.sha256(b"Filed long ago").hexdigest()
    path.write_bytes(b"First later edit")
    next_save = tmp_path / "editor.tmp"
    next_save.write_bytes(b"Second later edit")
    read = Path.read_bytes
    def editor(active):
        value = read(active)
        if active.name.startswith(INBOX + ".filing-") and next_save.exists():
            os.replace(next_save, path)
        return value
    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_bytes", editor)
        assert empty_inbox(tmp_path, sha) is False
    stored = list(tmp_path.glob(INBOX + ".filing-*"))
    assert len(stored) == 1 and stored[0].read_bytes() == b"First later edit"
    assert empty_inbox(tmp_path, sha) is False
    assert path.read_bytes() == b"Second later edit"
    assert [p.read_bytes() for p in tmp_path.glob(INBOX + ".filing-*")] == [b"First later edit"]
