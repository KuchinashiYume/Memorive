"""The command that agents, plugins and the Skill's scripts are given to start Memorive.

Setup puts an entry into the program folder that starts the version in use. The file of one version stops
working after an update (UPDATE_ACTIVE_VERSION_MISMATCH), and so did every agent configured with it.
"""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from memorive.desktop.api.research_memo import ResearchMemoMixin
from memorive.platform.program_entry import program_command
from memorive.research.workspace.developer_api import DeveloperAPI
from memorive.research.workspace.skill_bridge import transport


def packaged(monkeypatch, exe):
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"program")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    return exe


@pytest.fixture
def installed(monkeypatch, tmp_path):
    program = tmp_path / "Memorive"
    packaged(monkeypatch, program / "versions/v1/app/Memorive.exe")
    (program / "Memorive.exe").write_bytes(b"entry")
    (program / "memorive-launch.json").write_text("{}", encoding="utf-8")
    return program / "Memorive.exe"


def commands(tmp_path):
    """Every command Memorive gives to another program."""
    workspace = SimpleNamespace(store=SimpleNamespace(root=tmp_path / "workspace"))
    given = transport(workspace)
    developer = object.__new__(DeveloperAPI)
    developer.store, developer.client = workspace.store, lambda _: {}
    scoped = developer.config("client")
    window = object.__new__(ResearchMemoMixin)
    window.call, window._memo, window._source_root = lambda *_: None, workspace, tmp_path / "source"
    agent = window.memo_agent_config()
    return [given["command"][0], given["bridge"][0], scoped["command"][0], scoped["mcp"]["mcpServers"]["memorive"]["command"],
            agent["helper"], agent["mcpServers"]["memo"]["command"]]


def test_an_installed_program_gives_the_entry_that_starts_the_version_in_use(installed, tmp_path):
    assert commands(tmp_path) == [str(installed)] * 6


def test_a_portable_copy_gives_its_own_file(monkeypatch, tmp_path):
    # An update of the copy puts the entry in this file's place.
    exe = packaged(monkeypatch, tmp_path / "Memorive/Memorive.exe")
    assert commands(tmp_path) == [str(exe)] * 6


def test_an_installation_without_the_entry_gives_the_file_of_the_version(installed, tmp_path):
    installed.with_name("memorive-launch.json").unlink()
    assert program_command("--memo-agent", "unused") == [sys.executable, "--memo-agent"]


def test_run_from_source_gives_the_script():
    assert program_command("--memo-agent", Path("agent_entry.py")) == [sys.executable, "agent_entry.py"]
