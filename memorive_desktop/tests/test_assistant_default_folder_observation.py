from pathlib import Path

import pytest

from memorive.desktop.assistant.desktop import AssistantDesktop


@pytest.mark.parametrize("exists,change", [(False, True), (True, True), (True, False), (False, False)])
def test_default_shortcuts_can_be_loaded_after_directory_change(tmp_path, monkeypatch, exists, change):
    folder = tmp_path / "CC switch"
    if exists:
        folder.mkdir()
    real_is_dir = Path.is_dir
    observed = []

    def observe(path):
        answer = real_is_dir(path)
        if path == folder and not observed:
            observed.append(answer)
            if change:
                if answer:
                    folder.rmdir()
                else:
                    folder.mkdir()
        return answer

    monkeypatch.setattr(Path, "is_dir", observe)
    entries = AssistantDesktop.default_shortcut_entries("en-US", home=tmp_path, workspace_candidates=())
    assert AssistantDesktop._normalize_shortcut_entries(entries) == entries
    assert entries[1] == {"name": "CC SWITCH" if exists else "", "target": str(folder) if exists else ""}
