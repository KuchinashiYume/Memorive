import pytest
from memorive.research.workspace import project_folders as pf
from tests.test_project_folders import _bind, repo, ws


@pytest.mark.parametrize("action,edit", [
    ("bind", "change"), ("bind", "create"), ("bind", "remove"), ("unbind", "change"),
    ("unbind", "remove"), ("bind", None), ("unbind", None),
])
def test_later_editor_change_survives_a_multi_file_binding(ws, repo, monkeypatch, action, edit):
    agents = repo / "AGENTS.md"
    if edit != "create":
        agents.write_bytes(b"Original.\r\n")
    if action == "unbind":
        _bind(ws, repo)
    folders = pf.ProjectFolders(ws)
    before = ws.store.get("project", "default")
    link = repo / pf.LINK
    link_bytes = link.read_bytes() if link.exists() else None
    ignore = repo / pf.IGNORE
    ignore_bytes = ignore.read_bytes() if ignore.exists() else None
    shown = folders.preview("default", str(repo), action)
    changed = []
    def apply_edit(path):
        if not changed and edit and path in {link, ignore}:
            changed.append(True)
            if edit == "remove":
                agents.unlink()
            else:
                agents.write_bytes(b"Just edited.\r\n")
    write, remove = pf.write_atomic, pf.remove_file
    def after_write(path, data, **kwargs):
        write(path, data, **kwargs)
        apply_edit(path)
    def after_remove(path):
        remove(path)
        apply_edit(path)
    monkeypatch.setattr(pf, "write_atomic", after_write)
    monkeypatch.setattr(pf, "remove_file", after_remove)
    if edit is None:
        assert folders.apply("default", str(repo), action, shown["token"])["status"] in {"BOUND", "UNBOUND"}
        return
    with pytest.raises(ValueError, match="PROJECT_FOLDER_CHANGED"):
        folders.apply("default", str(repo), action, shown["token"])
    assert changed and ws.store.get("project", "default") == before
    assert (agents.read_bytes() if agents.exists() else None) == (None if edit == "remove" else b"Just edited.\r\n")
    assert (link.read_bytes() if link.exists() else None) == link_bytes
    assert (ignore.read_bytes() if ignore.exists() else None) == ignore_bytes
