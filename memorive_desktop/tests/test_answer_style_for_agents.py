"""The answer style the user picks in Memorive (Settings › User), as an Agent gets it: in memo.capabilities
(developer_api.py), in the program an Agent starts (headless_models.py) and in a hand-off (handoffs.py). It is the
text the desktop gives its own model, read again on every call. Models are stand-ins; nothing is sent.
"""
from __future__ import annotations

import json
from pathlib import Path

from memorive.desktop.settings.user_preferences import UserPreferences
from memorive.research.workspace.service import ResearchWorkspace, desktop_handoff
from tests.test_connected_questions import Desk
from tests.test_workspace_vision_and_handoffs import _attach, _thread

READER = {"name": "Agent", "enabled": True, "agent": "", "projects": ["*"], "connection_ids": [], "scopes": ["read"]}


def pick(preferences, style):
    """What the settings page saves when the user picks a style."""
    current = preferences.get()
    return preferences.save(config=dict(current["config"], answer_style=style), expected_revision=current["revision"])


def expression(prompt):
    """The style's text in a prompt the desktop sent its model."""
    return prompt.split("<ANSWER_EXPRESSION>\n", 1)[1].split("\n</ANSWER_EXPRESSION>", 1)[0]


def test_an_agent_reads_the_style_the_desktop_answers_in_and_a_new_one_on_its_next_call(tmp_path):
    desk = Desk(tmp_path)
    try:
        preferences = UserPreferences(tmp_path / "profile")
        desk.ws.user_preferences_get = preferences.get
        pick(preferences, "candid")
        reader = desk.ws.developer.save(READER)["id"]
        style = desk.ws.developer.call(reader, "memo.capabilities")["answer_style"]
        desk.ask()
        assert (style["id"], style["label"]) == ("candid", "直言不讳")
        assert style["instructions"] == expression(desk.shown[-1][1])
        pick(preferences, "efficient")
        changed = desk.ws.developer.call(reader, "memo.capabilities")["answer_style"]
        desk.ask()
        assert (changed["id"], changed["label"]) == ("efficient", "高效务实")
        assert changed["instructions"] == expression(desk.shown[-1][1]) != style["instructions"]
    finally:
        desk.ws.close()


def test_the_program_an_agent_starts_reads_the_style_saved_on_the_settings_page(tmp_path):
    from memorive.desktop.service.service_main import build_settings_controller
    from memorive.desktop.settings.service_adapter import SettingsServiceAdapter
    from memorive.platform.folders.policy import ProfileFolderManager
    from memorive.research.workspace import headless_models

    profile = tmp_path / "profile"
    settings = SettingsServiceAdapter(build_settings_controller(profile))
    current = settings.call("settings.user_get", {})
    settings.call("settings.user_save", {"config": dict(current["config"], answer_style="expansive"),
                                         "expected_revision": current["revision"]})
    location = ProfileFolderManager(profile).path_for("WORKSPACE") / "research_workspace"
    desktop = ResearchWorkspace(location)
    reader = desktop.developer.save(READER)["id"]
    (desktop.store.root / "desktop_binding.json").write_text(json.dumps({"profile_root": str(profile)}), encoding="utf-8")
    desktop.close()
    # Memorive.exe --memo-agent opens the workspace alone and binds it to the profile it was made in (agent_entry.py).
    agent = ResearchWorkspace(location)
    try:
        headless_models.bind(agent)
        assert agent.developer.call(reader, "memo.capabilities")["answer_style"]["id"] == "expansive"
        for language in ("en-US", "ja-JP"):
            state = settings.call("settings.revert", {})
            state["settings"]["preferences"]["language"] = language
            settings.call("settings.save", {"settings": state["settings"], "expected_revision": state["revision"]})
            thread = agent.thread_create("default")
            assert thread["title"] == {"en-US": "New conversation", "ja-JP": "新しい会話"}[language]
    finally:
        agent.close()


def test_a_handoff_carries_the_style_of_when_it_was_made(tmp_path):
    preferences = UserPreferences(tmp_path / "profile")
    ws = ResearchWorkspace(tmp_path / "ws", catalog=lambda: [], user_preferences_get=preferences.get)
    try:
        pick(preferences, "expansive")
        note = tmp_path / "note.md"
        note.write_text("Samples were incubated at 37 C.\nGrowth doubled after 20 minutes.\n", encoding="utf-8")
        thread = _thread(ws, profile_ref=None)
        assert _attach(ws, thread, note)["status"] == "COMPLETE"
        reader = ws.developer.save(READER)["id"]
        told = ws.developer.call(reader, "memo.capabilities")["answer_style"]
        made = desktop_handoff(ws, thread["id"], "What changed?", tmp_path / "handoff", agent=reader)
        folder = Path(made["path"])
        start = (folder / "START_HERE.md").read_text(encoding="utf-8")
        assert json.loads((folder / "handoff.json").read_text(encoding="utf-8"))["answer_style"] == told
        assert told["label"] in start and told["instructions"] in start
        # A style picked later is the next hand-off's: this one stays as it was made, and still holds.
        pick(preferences, "candid")
        assert ws.handoffs.validate_desktop(ws.store.get("desktop_handoff", made["id"]))["status"] == "READY"
        newer = ws.handoffs.create(thread["id"], "What changed?")
        exported = Path(ws.export_handoff(newer["id"])["path"]).read_text(encoding="utf-8")
        assert newer["answer_style"]["id"] == "candid" and newer["answer_style"]["instructions"] in exported
    finally:
        ws.close()
