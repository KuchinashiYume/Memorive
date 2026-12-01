"""A test window (ProductApi(system_effects_enabled=False), as the test console and the page checks build it)
opens nothing outside the program; the program's own window opens files, folders, Explorer, Notepad and web
pages (desktop/api/system_open.py) and the desk assistant's shortcuts (desktop/assistant/desktop.py).
"""
import os
import subprocess
from types import SimpleNamespace
import webbrowser

import pytest

from memorive.desktop.api.assistant import AssistantCallsMixin
from memorive.desktop.api.system_open import SystemOpenMixin
from memorive.desktop.assistant.desktop import AssistantDesktop


@pytest.fixture
def started(monkeypatch):
    calls = []
    monkeypatch.setattr(os, "startfile", lambda *args: calls.append(("startfile", *args)), raising=False)
    monkeypatch.setattr(subprocess, "Popen", lambda command, **_: calls.append(("Popen", command)) or SimpleNamespace(pid=7))
    monkeypatch.setattr(webbrowser, "open", lambda url, new: calls.append(("browser", url)) or True)
    return calls


def opened_by(effects_enabled, folder):
    window = SystemOpenMixin()
    window._system_effects_enabled = effects_enabled
    window._open_externally(folder)
    window._open_externally(folder / "a.md", "open")
    window._open_in_text_viewer(folder / "a.md")
    return [window._show_in_explorer(folder), window._show_in_explorer(folder / "a.md", select=True),
            window._open_web_page("https://example.org/")]


def test_a_test_window_opens_nothing(started, tmp_path):
    assert opened_by(False, tmp_path) == [None, None, True]
    assert started == []


def test_the_program_window_opens_what_it_is_asked_to(started, tmp_path):
    assert opened_by(True, tmp_path) == [7, 7, True]
    assert started[:2] == [("startfile", str(tmp_path)), ("startfile", str(tmp_path / "a.md"), "open")]
    assert started[3:] == [("Popen", ["explorer.exe", str(tmp_path)]),
                           ("Popen", ["explorer.exe", "/select,", str(tmp_path / "a.md")]),
                           ("browser", "https://example.org/")]


def test_a_desk_assistant_shortcut_in_a_test_window_is_checked_and_not_started(started, tmp_path):
    program = tmp_path / "editor.exe"
    program.write_bytes(b"")
    window = SimpleNamespace(_desk_assistant=object.__new__(AssistantDesktop), _system_effects_enabled=False)
    for target in (str(program), str(tmp_path), "https://example.org/"):
        assert AssistantCallsMixin.assistant_launch_target(window, {"target": target})["status"] == "LAUNCHED"
    assert started == []
    with pytest.raises(FileNotFoundError, match="ASSISTANT_SHORTCUT_TARGET_MISSING"):
        AssistantCallsMixin.assistant_launch_target(window, {"target": str(tmp_path / "gone.exe")})