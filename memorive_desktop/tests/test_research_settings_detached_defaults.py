"""Editing an open desktop settings document must not change another read before a save."""
from contextlib import ExitStack
from copy import deepcopy

import pytest

from memorive.research.workspace import research_settings
from memorive.research.workspace.service import ResearchWorkspace


@pytest.mark.parametrize("field", ["answer", "access", "custom_agents", "desktop_agents"])
def test_unsaved_settings_are_private_to_the_returned_document(tmp_path, monkeypatch, field):
    for name in ("UNSET", "ANSWER_PRESETS", "ACCESS_PRESETS"):
        monkeypatch.setattr(research_settings, name, deepcopy(getattr(research_settings, name)))
    with ExitStack() as stack:
        first, other = [ResearchWorkspace(tmp_path / name, catalog=lambda: []) for name in ("one", "two")]
        for workspace in (first, other):
            stack.callback(workspace.close)
        def read(workspace):
            return workspace.call("memo.research_settings", desktop=True)
        display = read(first)
        initial = deepcopy(display)
        independent = deepcopy(read(other))
        if field == "answer":
            display["presets"]["answers"][0]["context_chars"] = 12345
        elif field == "access":
            display["presets"]["access"][0]["scopes"].append("synthetic-scope")
        elif field == "custom_agents":
            display["config"]["agent"]["custom_agents"].append({"id": "unsaved"})
        else:
            display["config"]["agent"]["desktop_agents"]["unsaved"] = "preview"
        assert display != initial
        assert read(first) == initial
        assert read(other) == independent
