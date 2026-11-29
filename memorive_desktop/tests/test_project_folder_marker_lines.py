import pytest
from memorive.research.workspace.project_folders import BEGIN, END, ProjectFolders
from tests.test_project_folders import repo, ws


@pytest.mark.parametrize("action", ["bind", "unbind"])
@pytest.mark.parametrize("where", ["before_begin", "after_begin", "before_end", "after_end", "normal"])
def test_only_whole_marker_lines_delimit_owned_text(ws, repo, where, action):
    folders = ProjectFolders(ws)
    before = "User account of today's work."
    after = "Instructions after the managed section."
    opening = ("These markers are quoted: " if where == "before_begin" else "  ") + BEGIN
    opening += " quoted here." if where == "after_begin" else ""
    closing = ("An example: " if where == "before_end" else "") + END
    closing += " from the documentation." if where == "after_end" else ""
    data = b"\xef\xbb\xbf" + "\r\n".join([before, opening, "A paragraph.", closing, after, ""]).encode()
    path = repo / "AGENTS.md"
    path.write_bytes(data)
    if where == "normal":
        shown = folders.preview("default", str(repo), action)
        result = next(c for c in shown["changes"] if c["role"] == "agents")
        assert before in result["text"] and after in result["text"]
    else:
        with pytest.raises(ValueError, match="PROJECT_FOLDER_MARKERS_BROKEN"):
            folders.preview("default", str(repo), action)
    assert path.read_bytes() == data and not (repo / ".memorive").exists()
