from pathlib import Path
from types import SimpleNamespace

import pytest
from memorive.sessions.controller import state


def test_collision_preserves_existing_temporary(tmp_path, monkeypatch):
    monkeypatch.setattr(state.uuid, "uuid4", lambda: SimpleNamespace(hex="fixed"))
    destination = tmp_path / "state.json"
    temporary = tmp_path / ".state.json.fixed.next"
    temporary.write_bytes(b"owned by another writer")
    with pytest.raises(FileExistsError):
        state.SessionStateMixin._write_private_json(destination, {})
    assert temporary.read_bytes() == b"owned by another writer"


def test_cleanup_preserves_original_failure(tmp_path, monkeypatch):
    def replace(path, destination):
        raise PermissionError("replace failed")

    def unlink(path, **kwargs):
        raise OSError("cleanup failed")

    monkeypatch.setattr(Path, "replace", replace)
    monkeypatch.setattr(Path, "unlink", unlink)
    with pytest.raises(PermissionError, match="replace failed"):
        state.SessionStateMixin._write_private_json(tmp_path / "state.json", {})
