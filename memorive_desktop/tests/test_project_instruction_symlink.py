import os
from pathlib import Path

from memorive.research.workspace import project_folders
from tests.test_project_folders import _bind, repo, ws


def test_unbind_plans_one_write_for_linked_instruction_files(ws, repo, monkeypatch):
    agents = repo / "AGENTS.md"
    alias = repo / "CLAUDE.md"
    original = b"Original.\r\n"
    agents.write_bytes(original)
    _bind(ws, repo)
    read_bytes = Path.read_bytes
    realpath = os.path.realpath

    def linked_read(path):
        return read_bytes(agents if path == alias else path)

    def linked_realpath(path, *args, **kwargs):
        return realpath(agents if Path(path) == alias else path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_bytes", linked_read)
    monkeypatch.setattr(os.path, "realpath", linked_realpath)
    folders = project_folders.ProjectFolders(ws)
    shown = folders.preview("default", str(repo), "unbind")
    folders.apply("default", str(repo), "unbind", shown["token"])
    assert [c["role"] for c in shown["changes"] if c["role"] in ("agents", "claude")] == ["agents"]
    assert agents.read_bytes() == original
