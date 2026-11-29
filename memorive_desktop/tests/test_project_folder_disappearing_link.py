import pytest

from memorive.research.workspace import project_folders as pf
from tests.test_project_folders import _bind, _link, _memory, _moved, repo, ws


@pytest.mark.parametrize("mode", ["after_lookup", "already_gone", "invalid_json"])
def test_later_bound_folders_follow_when_first_link_goes_away(ws, repo, tmp_path, monkeypatch, mode):
    other = tmp_path / "other"
    other.mkdir()
    _bind(ws, repo)
    _bind(ws, other)
    moved = _moved(ws, tmp_path)
    try:
        link = repo / pf.LINK
        if mode == "already_gone":
            link.unlink()
        elif mode == "invalid_json":
            link.write_bytes(b"{")
        original = pf._read
        def read(path):
            if mode == "after_lookup" and path == link and path.is_file():
                path.unlink()
            return original(path)
        monkeypatch.setattr(pf, "_read", read)
        done = pf.ProjectFolders(moved).follow_moves()
        assert [r["folder"] for r in done] == [str(other.resolve())]
        assert _link(other)["memory_folder"] == str(_memory(moved))
        assert link.exists() == (mode == "invalid_json")
    finally:
        moved.close()
