"""The companion's call for the memory folder of its project (connections.memory_folder, connector.memory_folder): the
folder the settings page lists for the project (data_folder.py), or why there is none. Everything is written in a
temporary folder.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from memorive.research.workspace import companion
from memorive.research.workspace.service import ResearchWorkspace


def call(ws, connection, method):
    return companion.call(ws.connections, method, {"connection_id": connection["id"]})


def test_the_memory_folder_of_the_connection_s_project(tmp_path):
    data = tmp_path / "data"
    vault = tmp_path / "vault"
    vault.mkdir()
    ws = ResearchWorkspace(data / "workspace" / "research_workspace", catalog=lambda: [], recover=True)
    try:
        project = ws.project_save("Sleep study")
        connection = ws.connections.save(project["id"], "Notes", "obsidian", str(vault))
        found = call(ws, connection, "connector.memory_folder")
        folder = data.resolve() / "projects"
        assert found["project_name"] == "Sleep study"
        assert json.loads((tmp_path / found["path"] / "project.json").read_text(encoding="utf-8"))["id"] == project["id"]
        assert (tmp_path / found["path"]).parent == folder
        other = ws.connections.save("default", "Other", "obsidian", str(vault))
        assert call(ws, other, "connector.memory_folder")["path"] != found["path"]
    finally:
        ws.close()


def test_a_workspace_outside_a_data_folder_has_none(tmp_path):
    vault = tmp_path / "vault"
    vault.mkdir()
    ws = ResearchWorkspace(tmp_path / "workspace", catalog=lambda: [])
    try:
        connection = ws.connections.save("default", "Notes", "obsidian", str(vault))
        assert call(ws, connection, "connector.memory_folder") == {"path": None, "reason": "NOT_A_DATA_FOLDER"}
    finally:
        ws.close()


def _knowledge_note(ws, project):
    """A file Memorive wrote into the project's memory folder."""
    folder = Path(companion.call(ws.connections, "connector.memory_folder", {"connection_id": project})["path"])
    note = folder / "knowledge" / "[K-TEST] written by Memorive.md"
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text("---\nid: \"fb_test\"\n---\nGrowth doubled.\n", encoding="utf-8")
    return folder, note


def test_memorive_s_own_records_are_not_brought_in_as_material(tmp_path):
    data = tmp_path / "data"
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "mine.md").write_text("# Mine\n\nA note of my own.\n", encoding="utf-8")
    ws = ResearchWorkspace(data / "workspace" / "research_workspace", catalog=lambda: [], recover=True)
    try:
        notes = ws.connections.save("default", "Notes", "obsidian", str(vault))
        folder, note = _knowledge_note(ws, notes["id"])
        # The memory folder opened as a vault of its own.
        own = ws.connections.save("default", "Memory", "obsidian", str(folder))
        blocked = ws.connections.preview(own["id"], paths=[str(note.relative_to(folder))])
        assert [i["problem"] for i in blocked["items"]] == ["SOURCE_IS_MEMORIVE_DATA"]
        # The memory folder reached through a junction in the vault.
        made = subprocess.run(["cmd", "/c", "mklink", "/J", str(vault / "Memorive memory"), str(folder)], capture_output=True)
        if made.returncode == 0:
            through = ws.connections.preview(notes["id"], paths=["Memorive memory/knowledge/" + note.name, "mine.md"])
            problems = {i["title"]: i.get("problem") for i in through["items"]}
            # A junction is refused already as a link out of the vault; either way it is not brought in.
            assert problems[note.stem] in {"SOURCE_LINK_REJECTED", "SOURCE_IS_MEMORIVE_DATA"} and problems["mine"] is None
    finally:
        ws.close()
