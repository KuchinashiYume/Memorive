"""Getting a companion in place (research/workspace/companion_setup.py) and the window's actions for it (desktop/api/research_memo.py).
The folders of the two apps are made-up ones.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from memorive.desktop.api.research_memo import ResearchMemoMixin
from memorive.research.workspace import companion_setup
from tests.test_connected_questions import Desk

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def roaming(tmp_path, monkeypatch):
    folder = tmp_path / "roaming"
    monkeypatch.setenv("APPDATA", str(folder))
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path / "home"))
    return folder


def library(folder):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "zotero.sqlite").write_bytes(b"")
    return str(folder)


def profile(roaming, name, preferences="", default=False, section="Profile0"):
    folder = roaming / "Zotero/Zotero/Profiles" / name
    folder.mkdir(parents=True)
    (folder / "prefs.js").write_text(preferences, encoding="utf-8")
    with open(roaming / "Zotero/Zotero/profiles.ini", "a", encoding="utf-8") as file:
        file.write(f"[{section}]\nName={name}\nIsRelative=1\nPath=Profiles/{name}\n" + ("Default=1\n" if default else "") + "\n")


# where the apps have their folders

def test_the_vaults_of_obsidian_the_one_opened_last_first(roaming, tmp_path):
    for name in ("Old", "New", "Gone"):
        (tmp_path / name / ".obsidian").mkdir(parents=True)
    (tmp_path / "Gone/.obsidian").rmdir()
    (roaming / "obsidian").mkdir(parents=True)
    (roaming / "obsidian/obsidian.json").write_text(json.dumps({"vaults": {
        "a": {"path": str(tmp_path / "Old"), "ts": 1}, "b": {"path": str(tmp_path / "New"), "ts": 9}, "c": {"path": str(tmp_path / "Gone"), "ts": 10},
        "d": {}}}), encoding="utf-8")
    assert [(v["name"], v["path"]) for v in companion_setup.places()["obsidian"]] == [("New", str(tmp_path / "New")), ("Old", str(tmp_path / "Old"))]


def test_the_data_folder_of_zotero_is_the_usual_one_or_the_chosen_one(roaming, tmp_path):
    usual, chosen, linked = library(tmp_path / "home/Zotero"), library(tmp_path / "D" / "Library"), tmp_path / "Linked"
    linked.mkdir()
    profile(roaming, "first", 'user_pref("extensions.zotero.dataDir", ' + json.dumps(str(tmp_path / "not used")) + ');\n')
    profile(roaming, "second", 'user_pref("extensions.zotero.useDataDir", true);\nuser_pref("extensions.zotero.dataDir", ' + json.dumps(chosen)
            + ');\nuser_pref("extensions.zotero.baseAttachmentPath", ' + json.dumps(str(linked)) + ');\nuser_pref("other", "x");\n', True, "Profile1")
    found = companion_setup.places()["zotero"]
    assert [(f["path"], f["attachments"]) for f in found] == [(chosen, [str(linked)]), (usual, [])]


@pytest.mark.parametrize("said", ["", "{", "[]", '{"vaults": 3}'])
def test_without_the_apps_there_is_nothing_to_choose(roaming, said):
    assert companion_setup.places() == {"obsidian": [], "zotero": []}
    (roaming / "obsidian").mkdir(parents=True)
    (roaming / "obsidian/obsidian.json").write_text(said, encoding="utf-8")
    assert companion_setup.places()["obsidian"] == []


# the companion in a vault

def test_the_companion_is_put_into_the_vault_and_updated_there(tmp_path):
    shipped, vault = ROOT / "integrations/obsidian/memorive-companion", tmp_path / "vault"
    with pytest.raises(ValueError, match="VAULT_NOT_OPENED"):
        companion_setup.install_obsidian(shipped, vault)
    other = vault / ".obsidian/plugins/other/main.js"
    other.parent.mkdir(parents=True)
    other.write_text("other", encoding="utf-8")
    version = json.loads((shipped / "manifest.json").read_text("utf-8"))["version"]
    assert companion_setup.install_obsidian(shipped, vault) == {
        "status": "INSTALLED", "path": str(vault / ".obsidian/plugins/memorive-companion"), "version": version, "before": None}
    folder = vault / ".obsidian/plugins/memorive-companion"
    (folder / "data.json").write_text('{"connection": "conn_x"}', encoding="utf-8")
    (folder / "manifest.json").write_text('{"version": "1.0.0"}', encoding="utf-8")
    assert companion_setup.install_obsidian(shipped, vault)["before"] == "1.0.0"
    assert sorted(f.name for f in folder.iterdir()) == ["data.json", "main.js", "manifest.json", "styles.css"]
    assert (folder / "data.json").read_text("utf-8") == '{"connection": "conn_x"}' and other.read_text("utf-8") == "other"
    assert (folder / "main.js").read_bytes() == (shipped / "main.js").read_bytes()


def test_a_connection_is_known_without_opening_the_workspace(tmp_path):
    assert companion_setup.connected(tmp_path / "workspace") is False and not (tmp_path / "workspace").exists()
    desk = Desk(tmp_path)
    try:
        assert companion_setup.connected(desk.ws.store.root) is True
        for c in (desk.notes, desk.library):
            c = desk.connections.connection(c["id"])
            desk.connections.save("default", c["name"], c["provider"], c["root"], c["id"], c["revision"], enabled=False)
        assert companion_setup.connected(desk.ws.store.root) is False
    finally:
        desk.ws.close()


# the window

@pytest.fixture
def window(tmp_path, monkeypatch):
    desk = Desk(tmp_path)
    made = object.__new__(ResearchMemoMixin)
    made._memo, made._source_root, made.desk, made.opened = desk.ws, ROOT / "source", desk, []
    made._system_effects_enabled = True
    made.call = lambda method, params: desk.ws.call(method, params, desktop=True)
    made._profile_path = lambda name: tmp_path / "profile"
    monkeypatch.setattr(os, "startfile", made.opened.append, raising=False)
    yield made
    desk.ws.close()


def test_an_excerpt_opens_in_the_app_it_came_from(window):
    found = window.desk.connections.search(window.desk.notes["id"], "pressure rise doubted")["results"][0]
    window.memo_open_source({"evidence_id": found["id"], "project": "default", "expected_hash": found["content_hash"]})
    assert window.opened == ["obsidian://open?vault=vault&file=meeting.md"]
    # Viewed outside, it is the material's own file, which no answer names.
    window.memo_open_evidence({"evidence_id": found["id"], "project": "default", "expected_hash": found["content_hash"]})
    assert "pressure rise" in Path(window.opened[-1]).read_text(encoding="utf-8")


def test_the_window_shows_what_an_app_sent(window):
    assert window.memo_companions_ready() == {"waiting": []}
    preview = window.desk.connections.preview(window.desk.notes["id"], paths=["meeting.md"], confirm_in_app=True)
    [row] = window.memo_companions_ready()["waiting"]
    assert (row["id"], row["connection_name"], row["project"]) == (preview["id"], "Notes", "default")


def test_a_window_without_connections_opens_no_workspace(tmp_path):
    window = object.__new__(ResearchMemoMixin)
    window._profile_path = lambda name: tmp_path
    window.call = lambda *_: pytest.fail("the workspace was opened")
    assert window.memo_companions_ready() == {"waiting": []}


def test_the_window_installs_the_companion_of_a_vault(window):
    (window.desk.vault / ".obsidian").mkdir()
    notes = {"connection_id": window.desk.notes["id"]}
    state = window.memo_companion_state(notes)
    assert state["installed"] is None
    window.memo_companion_install(notes)
    assert window.memo_companion_state(notes) == {"shipped": state["shipped"], "installed": state["shipped"]}
    with pytest.raises(ValueError, match="CONNECTION_INVALID"):
        window.memo_companion_install({"connection_id": window.desk.library["id"]})
