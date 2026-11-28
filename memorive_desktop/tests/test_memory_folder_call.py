"""The companion's call for the memory folder of its project (connections.memory_folder, connector.memory_folder): the
folder the settings page lists for the project (data_folder.py), or why there is none. Everything is written in a
temporary folder.
"""
from __future__ import annotations

import json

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
