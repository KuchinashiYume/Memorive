"""Which research workspace an agent opens: the program's own, wherever the data is now.

The configurations Memorive gives to agents named the workspace by its path. After the data was moved to another drive
they led nowhere, or, while the old folder was still there, to the old data.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import integrated_agent
import product_identity
import update_startup
from data_move import record
from memorive.desktop.api.research_memo import ResearchMemoMixin
from memorive.platform.folders import ProfileFolderManager
from memorive.research.workspace.developer_api import DeveloperAPI
from memorive.research.workspace.skill_bridge import transport

PACKAGE = product_identity.BINDING["package_id"]


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def workspace_in(data, package=PACKAGE):
    state = product_identity.private_state(data / "localappdata/Memorive/desktop-review", package)
    return ProfileFolderManager(state / "profile").path_for("WORKSPACE") / "research_workspace"


@pytest.fixture
def installed(tmp_path, monkeypatch):
    """A program whose data was moved from C to D, and once before."""
    program = tmp_path / "Memorive"
    exe = program / "versions/v1/app/Memorive.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"program")
    (program / "Memorive.exe").write_bytes(b"entry")
    save(program / "memorive-launch.json", {})
    data = tmp_path / "D" / "Memorive-Data"
    save(program / "current.json", {"data_root": str(data)})
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    monkeypatch.setattr(update_startup, "acquire", lambda: None)  # no update was activated
    return SimpleNamespace(program=program, data=data, workspace=workspace_in(data), former=tmp_path / "C" / "Memorive-Data",
                           first=tmp_path / "first place")


def moved(installed):
    save(installed.program / record.FILE, {"schema": record.SCHEMA, "former": [
        {"data_root": str(installed.first)}, {"data_root": str(installed.former)}]})


def given_to_agents(workspace):
    """The arguments in every configuration Memorive gives to another program."""
    owner = SimpleNamespace(store=SimpleNamespace(root=workspace))
    developer = object.__new__(DeveloperAPI)
    developer.store, developer.client = owner.store, lambda _: {}
    scoped = developer.config("client")
    window = object.__new__(ResearchMemoMixin)
    window.call, window._memo, window._source_root = lambda *_: None, owner, workspace / "source"
    agent = window.memo_agent_config()
    return [transport(owner)["command"][1:], scoped["command"][1:], scoped["mcp"]["mcpServers"]["memorive"]["args"],
            agent["mcpServers"]["memo"]["args"]]


def test_agents_are_not_told_where_the_programs_own_workspace_is(installed):
    assert given_to_agents(installed.workspace) == [
        ["--memo-agent"], ["--memo-agent", "--client", "client"], ["--memo-agent", "--client", "client", "--mcp"],
        ["--memo-agent", "--mcp"]]


def test_agents_are_told_where_another_workspace_is(installed, tmp_path):
    """That of a test console's session, for one."""
    other = tmp_path / "session" / "research_workspace"
    assert all(["--workspace", str(other)] == arguments[1:3] for arguments in given_to_agents(other))


def test_run_from_source_agents_are_told(tmp_path):
    assert all("--workspace" in arguments for arguments in given_to_agents(tmp_path / "workspace"))


def opened(*arguments, monkeypatch, own=True):
    """The arguments the agent's entry gets when the program is started with these."""
    from memorive.research.workspace import agent_entry, evidence_links
    # This fixture supplies a placeholder launcher, without a PyInstaller bundle.
    listeners = []
    monkeypatch.setattr(evidence_links, "start_packaged_listener", listeners.append)
    seen = []
    monkeypatch.setattr(agent_entry, "main", lambda: seen.extend(sys.argv[1:]) or 0)
    monkeypatch.setattr(integrated_agent, "attach_stdio", lambda: None)
    monkeypatch.setattr(sys, "argv", ["Memorive.exe", *arguments])
    assert integrated_agent.main() == 0
    if own:
        assert [p.resolve() for p in listeners] == [integrated_agent.own_workspace().resolve()]
    else:
        assert listeners == []
    return seen


def test_an_agent_that_names_no_workspace_opens_the_programs_own(installed, monkeypatch):
    assert opened("--memo-agent", "--client", "c", "--mcp", monkeypatch=monkeypatch) == [
        "--workspace", str(installed.workspace), "--client", "c", "--mcp"]


def test_after_an_update_it_is_the_one_the_update_selected(installed, monkeypatch):
    state = installed.data / "localappdata/Memorive/desktop-review/state/private-profiles/earlier-package"
    monkeypatch.setattr(update_startup, "acquire", lambda: {"state_root": str(state)})
    assert opened("--memo-agent", "--mcp", monkeypatch=monkeypatch)[1] == str(workspace_in(installed.data, "earlier-package"))


def test_after_an_earlier_version_was_uninstalled_it_is_the_one_that_version_used(installed, monkeypatch):
    desktop = installed.data / "localappdata/Memorive/desktop-review"
    kept, _ = product_identity.select_private_test_state(desktop, "earlier-package")
    assert kept.name == "earlier-package"
    assert opened("--memo-agent", "--mcp", monkeypatch=monkeypatch)[1] == str(workspace_in(installed.data, "earlier-package"))


@pytest.mark.parametrize("written", [str, lambda path: str(path).upper(), lambda path: path.as_posix(),
                                     lambda path: chr(92) * 2 + "?" + chr(92) + str(path)])
def test_an_agent_that_names_the_old_place_opens_the_data_where_it_is_now(installed, monkeypatch, written):
    moved(installed)
    for former in (installed.former, installed.first):
        path = written(workspace_in(former))
        for arguments in (["--workspace", path], ["--workspace=" + path]):
            found = opened("--memo-agent", *arguments, "--mcp", monkeypatch=monkeypatch)
            assert Path(found[-2].removeprefix("--workspace=")) == installed.workspace and found[-1] == "--mcp"


def test_the_old_place_is_not_opened_while_it_is_still_there(installed, monkeypatch):
    moved(installed)
    old = workspace_in(installed.former)
    save(old / "research_workspace_v1.sqlite3", "the data before it was moved")
    assert opened("--memo-agent", "--workspace", str(old), "--mcp", monkeypatch=monkeypatch)[1] == str(installed.workspace)


def test_another_workspace_is_opened_where_it_is(installed, monkeypatch, tmp_path):
    moved(installed)
    for other in (tmp_path / "mine", installed.former.with_name("Memorive-Data 2") / "workspace", installed.workspace):
        args = opened("--memo-agent", "--workspace", str(other), "--mcp",
                      monkeypatch=monkeypatch, own=other == installed.workspace)
        assert args[1] == str(other)


def test_a_record_that_cannot_be_read_opens_nothing(installed, monkeypatch, capsys):
    save(installed.program / record.FILE, ["not a record"])
    monkeypatch.setattr(sys, "argv", ["Memorive.exe", "--memo-agent", "--workspace", str(installed.former / "x"), "--mcp"])
    monkeypatch.setattr(integrated_agent, "attach_stdio", lambda: None)
    assert integrated_agent.main() == 2 and "DATA_MOVES_RECORD_INVALID" in capsys.readouterr().err
