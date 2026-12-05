"""The settings page's calls on the data folder (research/workspace/data_folder.py): the projects' memory folders,
opening them, and the rebuild from files in a thread."""
from __future__ import annotations

import time

import pytest

from memorive.research.workspace.project_folders import ProjectFolders
from memorive.research.workspace.service import ResearchWorkspace


@pytest.fixture
def workspace(tmp_path):
    ws = ResearchWorkspace(tmp_path / "data" / "workspace" / "research_workspace", recover=True)
    yield ws
    ws.close()


def _finished(ws):
    for _ in range(200):
        rebuild = ws.call("memo.memory_folder", {}, desktop=True)["rebuild"]
        if rebuild["state"] in {"DONE", "REFUSED"}:
            return rebuild
        time.sleep(0.05)
    raise AssertionError("rebuild did not finish")


def test_the_memory_folder_lists_each_project_with_its_folder(workspace, tmp_path):
    workspace.project_save("Sleep study")
    state = workspace.call("memo.memory_folder", {}, desktop=True)
    assert state["path"] == str((tmp_path / "data" / "projects").resolve())
    assert {p["name"] for p in state["projects"]} >= {"Sleep study"}
    assert all(p["path"] and p["path"].startswith(state["path"]) for p in state["projects"])
    assert state["rebuild"] is None


def test_the_memory_folder_lists_the_folders_a_project_is_connected_to(workspace, tmp_path):
    # The settings page lists them under the project and disconnects them from there.
    repo = tmp_path / "code" / "repo"
    repo.mkdir(parents=True)
    folders = ProjectFolders(workspace)

    def bound():
        state = workspace.call("memo.memory_folder", {}, desktop=True)
        return next(p["bound"] for p in state["projects"] if p["id"] == "default")

    assert bound() == []
    for action in ("bind", "unbind"):
        shown = folders.preview("default", str(repo), action)
        folders.apply("default", str(repo), action, shown["token"])
        assert bound() == ([str(repo.resolve())] if action == "bind" else [])

def test_a_rebuild_runs_in_the_background_and_reports_when_done(workspace):
    workspace.project_save("Sleep study")
    started = workspace.call("memo.rebuild_index", {}, desktop=True)
    assert started["state"] in {"WAITING", "RUNNING"}
    rebuild = _finished(workspace)
    assert rebuild["state"] == "DONE" and rebuild["records"]["project"] == 2 and rebuild["problems"] == 0
    assert rebuild["finished"] and rebuild["check"] is False


def test_a_check_only_reports(workspace):
    workspace.call("memo.rebuild_index", {"check": True}, desktop=True)
    rebuild = _finished(workspace)
    assert rebuild["state"] == "DONE" and rebuild["check"] is True and rebuild["files_behind"] == 0


def test_a_refused_rebuild_says_why(workspace, monkeypatch):
    def refused():
        raise ValueError("REBUILD_FILES_BEHIND:project:x")

    monkeypatch.setattr(workspace.store, "rebuild_from_files", refused)
    workspace.call("memo.rebuild_index", {}, desktop=True)
    rebuild = _finished(workspace)
    assert rebuild == dict(rebuild, state="REFUSED", reason="REBUILD_FILES_BEHIND")


def test_a_note_that_cannot_be_read_held_no_write_and_goes(workspace):
    folder = workspace.store.root / workspace.store.UNFINISHED
    folder.mkdir(exist_ok=True)
    (folder / "write_x.json").write_text("[", encoding="utf-8")
    workspace.store.bring_up_to_files()
    assert not (folder / "write_x.json").exists()


def test_opening_a_folder_that_is_not_there_says_so(workspace, monkeypatch):
    import os
    opened = []
    monkeypatch.setattr(os, "startfile", opened.append, raising=False)
    assert workspace.call("memo.memory_folder_open", {"project": "no_such"}, desktop=True) == {
        "ok": False, "reason": "PROJECT_FOLDER_NOT_FOUND"}
    result = workspace.call("memo.memory_folder_open", {}, desktop=True)
    assert result["ok"] is True and opened == [result["folder"]]


def test_a_workspace_outside_a_data_folder_has_no_memory_folder(tmp_path):
    ws = ResearchWorkspace(tmp_path / "elsewhere")
    try:
        assert ws.call("memo.memory_folder", {}, desktop=True)["reason"] == "NOT_A_DATA_FOLDER"
        assert ws.call("memo.rebuild_index", {}, desktop=True) == {"state": "REFUSED", "reason": "REBUILD_NOT_A_DATA_FOLDER"}
    finally:
        ws.close()
