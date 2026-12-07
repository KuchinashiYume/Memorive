"""The Agents on this computer and their accesses, a switch each (research/workspace/agent_connect.py).

The Agents here are stand-ins: a folder that is the whole PATH of the test, with a .cmd wrapper per program that runs
fake_agent.py with Python, which keeps the MCP servers it was told of in a file beside it; and a home folder of the
test in place of the user's. No real Agent is run, and nothing under the user's home is read or written.
"""
from __future__ import annotations

import json
import os
import sys
import tomllib

import pytest
import yaml

from memorive.research.workspace import agent_connect
from memorive.research.workspace.agent_connect import command_line
from memorive.research.workspace.service import AGENT_CONNECT_METHODS, ResearchWorkspace

pytestmark = pytest.mark.skipif(os.name != "nt", reason="the stand-ins are Windows .cmd wrappers")

FAKE = r'''
import json, os, sys
from pathlib import Path
here = Path(__file__).parent
name, args = sys.argv[1], sys.argv[2:]
with open(here / "calls.jsonl", "a", encoding="utf-8") as f:
    f.write(json.dumps([name, *args]) + "\n")
state_file = here / (name + ".json")
servers = json.loads(state_file.read_text(encoding="utf-8")) if state_file.exists() else {}
words = [a for a in args if a not in ("--scope", "user")]
if words[:2] == ["mcp", "add"]:
    if os.environ.get("FAKE_AGENT_FAIL"):
        sys.stderr.write("\nconfig is locked by another process\nsecond line\n"); sys.exit(2)
    if words[2] in servers:
        sys.stderr.write("MCP server %s already exists\n" % words[2]); sys.exit(1)
    servers[words[2]] = words[4:]
elif words[:2] == ["mcp", "remove"]:
    if words[2] not in servers:
        sys.stderr.write("No MCP server named %s\n" % words[2]); sys.exit(1)
    del servers[words[2]]
else:
    sys.exit(3)
state_file.write_text(json.dumps(servers), encoding="utf-8")
'''


@pytest.fixture
def here(tmp_path, monkeypatch):
    """This computer for the test: `here.programs(...)` puts stand-ins on PATH, `here.homes(...)` makes home folders."""
    folder, home = tmp_path / "programs", tmp_path / "home"
    folder.mkdir()
    home.mkdir()
    (folder / "fake_agent.py").write_text(FAKE, encoding="utf-8")
    monkeypatch.setenv("PATH", str(folder))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("FAKE_AGENT_FAIL", raising=False)
    assert agent_connect.home() == home

    class Here:
        def programs(self, *names):
            for name in names:
                (folder / f"{name}.cmd").write_text(f'@"{sys.executable}" "%~dp0fake_agent.py" {name} %*\r\n', encoding="utf-8")

        def homes(self, *names):
            for name in names:
                (home / name).mkdir(parents=True)

        def calls(self):
            log = folder / "calls.jsonl"
            return [json.loads(l) for l in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []

        def servers(self, name):
            state = folder / f"{name}.json"
            return json.loads(state.read_text(encoding="utf-8")) if state.exists() else {}
    return Here()


@pytest.fixture
def ws(tmp_path):
    made = ResearchWorkspace(tmp_path / "ws", catalog=lambda: [])
    yield made
    made.close()


def call(ws, method, **p):
    return ws.call(method, p, desktop=True)


def table(ws):
    return {r["id"]: r for r in call(ws, "memo.agent_detect")["agents"]}


def accesses(ws):
    return ws.store.list("developer_client")


def command_of(ws, row):
    return call(ws, "memo.developer_config", client_id=row["client_id"])["command"] + ["--mcp"]


def test_the_window_has_the_four_methods_of_the_module(ws):
    assert AGENT_CONNECT_METHODS == agent_connect.METHODS
    with pytest.raises(ValueError, match="METHOD_NOT_ALLOWED"):
        ws.call("memo.agent_detect", {})
    for method, p in (("memo.agent_detect", {"id": "codex"}), ("memo.agent_connect", {}), ("memo.agent_connect", {"agent": "codex"}),
                      ("memo.agent_disconnect", {"id": 3}), ("memo.agent_add", {"id": "x"})):
        with pytest.raises(ValueError, match="API_ARGUMENTS_INVALID"):
            ws.call(method, p, desktop=True)
    with pytest.raises(ValueError, match="AGENT_NOT_FOUND"):
        call(ws, "memo.agent_connect", id="client_none")


def test_agents_are_found_by_a_program_on_path_or_their_home_folder(ws, here):
    here.homes(".gemini")   # Gemini CLI's alone is no folder of Antigravity
    assert call(ws, "memo.agent_detect")["agents"] == []
    here.programs("claude", "cursor-agent")
    here.homes(".gemini/antigravity-cli", ".config/opencode")
    rows = call(ws, "memo.agent_detect")["agents"]
    assert [r["id"] for r in rows] == ["claude-code", "cursor", "antigravity", "opencode"]
    assert [r["name"] for r in rows] == ["Claude Code", "Cursor", "Antigravity", "OpenCode"]
    assert all(r["found"] and not r["connected"] and r["client_id"] is None and r["form"] is None for r in rows)
    assert [r["command"] for r in rows] == [True, False, False, False] and here.calls() == []


def test_codex_is_switched_on_by_its_own_command_with_a_read_access_to_every_project(ws, here):
    here.programs("codex")
    row = call(ws, "memo.agent_connect", id="codex")
    [access] = accesses(ws)
    assert (row["connected"], row["command"], row["form"], row["error"], row["client_id"]) == (True, True, None, None, access["id"])
    assert (access["agent"], access["enabled"], access["projects"], access["scopes"]) == ("codex", True, ["*"], ["read", "events"])
    command = command_of(ws, row)
    # An entry left from before goes first; the Agent is then given the command that runs Memorive for this access.
    assert here.calls() == [["codex", "mcp", "remove", "memorive"], ["codex", "mcp", "add", "memorive", "--", *command]]
    assert here.servers("codex") == {"memorive": command} and table(ws)["codex"]["connected"]

    row = call(ws, "memo.agent_disconnect", id="codex")
    assert (row["connected"], row["error"]) == (False, None) and here.servers("codex") == {}
    assert here.calls()[-1] == ["codex", "mcp", "remove", "memorive"] and accesses(ws)[0]["enabled"] is False


def test_antigravity_is_told_by_its_cli_and_without_it_given_the_file_of_its_servers(ws, here):
    here.programs("antigravity")
    row = call(ws, "memo.agent_connect", id="antigravity")
    told = json.loads(row["form"]["text"])["mcpServers"]["memorive"]
    assert (row["found"], row["command"], row["form"]["file"]) == (True, False, "~/.gemini/config/mcp_config.json")
    assert [told["command"], *told["args"]] == command_of(ws, row) and here.calls() == []
    here.programs("agy")
    row = call(ws, "memo.agent_connect", id="antigravity")
    assert (row["connected"], row["command"], row["form"]) == (True, True, None)
    assert here.calls() == [["agy", "mcp", "remove", "memorive"], ["agy", "mcp", "add", "memorive", "--", *command_of(ws, row)]]
    assert not call(ws, "memo.agent_disconnect", id="antigravity")["connected"] and here.servers("agy") == {}


def test_claude_code_is_given_memorive_in_every_folder_and_switching_again_keeps_one_access(ws, here):
    here.programs("claude")
    first = call(ws, "memo.agent_connect", id="claude-code")
    call(ws, "memo.agent_disconnect", id="claude-code")
    again = call(ws, "memo.agent_connect", id="claude-code")
    assert again["connected"] and again["client_id"] == first["client_id"] and len(accesses(ws)) == 1
    adds = [c for c in here.calls() if c[1:3] == ["mcp", "add"]]
    assert len(adds) == 2 and adds[0][:7] == ["claude", "mcp", "add", "--scope", "user", "memorive", "--"]
    assert list(here.servers("claude")) == ["memorive"]


def test_an_agent_without_its_own_command_is_switched_on_here_and_given_its_entry(ws, here):
    here.programs("dsh")
    here.homes(".codex", ".cursor")
    dsh = call(ws, "memo.agent_connect", id="deepseek-harness")
    (entry,), = (e["insert"] for e in yaml.safe_load(dsh["form"]["text"]))
    assert dsh["connected"] and not dsh["command"] and [entry["config"]["command"], *entry["config"]["args"]] == command_of(ws, dsh)
    # Codex is here by its home folder only: without its program its own command cannot be run.
    codex = call(ws, "memo.agent_connect", id="codex")
    told = tomllib.loads(codex["form"]["text"])["mcp_servers"]["memorive"]
    assert codex["connected"] and not codex["command"] and [told["command"], *told["args"]] == command_of(ws, codex)
    cursor = call(ws, "memo.agent_connect", id="cursor")
    told = json.loads(cursor["form"]["text"])["mcpServers"]["memorive"]
    assert cursor["form"]["file"] is None and [told["command"], *told["args"]] == command_of(ws, cursor)
    assert here.calls() == []
    off = call(ws, "memo.agent_disconnect", id="deepseek-harness")
    assert (off["connected"], off["form"]) == (False, None) and here.calls() == []


def test_an_access_the_agent_already_has_is_turned_on_as_it_was_set_and_all_are_turned_off(ws, here):
    here.programs("codex")
    kept = {"name": "My Codex", "enabled": False, "agent": "codex", "projects": ["default"], "connection_ids": [], "scopes": ["read", "events", "draft"]}
    mine = call(ws, "memo.developer_save", config=kept)
    row = call(ws, "memo.agent_connect", id="codex")
    assert row["client_id"] == mine["id"] and row["name"] == "Codex" and len(accesses(ws)) == 1
    assert {k: accesses(ws)[0][k] for k in kept} == dict(kept, enabled=True)
    call(ws, "memo.developer_save", config=dict(kept, name="Second Codex", enabled=True))
    assert not call(ws, "memo.agent_disconnect", id="codex")["connected"]
    assert [a["enabled"] for a in accesses(ws)] == [False, False]


def test_a_failed_command_gives_its_reason_and_turns_a_new_access_off(ws, here, monkeypatch):
    here.programs("codex")
    monkeypatch.setenv("FAKE_AGENT_FAIL", "1")
    row = call(ws, "memo.agent_connect", id="codex")
    assert (row["connected"], row["error"], row["detail"]) == (False, "AGENT_COMMAND_FAILED", "config is locked by another process")
    assert accesses(ws)[0]["enabled"] is False and table(ws)["codex"]["error"] is None
    monkeypatch.delenv("FAKE_AGENT_FAIL")
    assert call(ws, "memo.agent_connect", id="codex")["connected"]


def test_an_agent_found_nowhere_is_added_by_its_name(ws, here):
    row = call(ws, "memo.agent_add", name="  Lab Agent ")
    [access] = accesses(ws)
    told = json.loads(row["form"]["text"])["mcpServers"]["memorive"]
    assert (row["id"], row["agent"], row["name"], row["found"], row["connected"]) == (access["id"], "", "Lab Agent", False, True)
    assert (access["projects"], access["scopes"]) == (["*"], ["read", "events"]) and [told["command"], *told["args"]] == command_of(ws, row)
    assert not call(ws, "memo.agent_disconnect", id=row["id"])["connected"]
    # The same name again switches that row on; the name of an Agent this program knows is that Agent's row.
    assert call(ws, "memo.agent_add", name="lab agent")["id"] == row["id"] and len(accesses(ws)) == 1
    cursor = call(ws, "memo.agent_add", name="Cursor")
    assert (cursor["id"], cursor["agent"], cursor["found"], cursor["connected"]) == ("cursor", "cursor", False, True)
    assert [r["id"] for r in call(ws, "memo.agent_detect")["agents"]] == ["cursor", row["id"]]
    with pytest.raises(ValueError, match="CLIENT_SETTINGS_INVALID"):
        call(ws, "memo.agent_add", name=" ")


def test_an_access_may_name_any_agent_of_the_skill_list(ws):
    saved = call(ws, "memo.developer_save", config={"name": "Gemini", "enabled": True, "agent": "antigravity", "projects": ["*"], "connection_ids": [], "scopes": ["read"]})
    assert saved["agent"] == "antigravity"
    for other in ("somebody", "gemini-cli"):
        with pytest.raises(ValueError, match="CLIENT_SETTINGS_INVALID"):
            call(ws, "memo.developer_save", config={"name": "X", "enabled": True, "agent": other, "projects": ["*"], "connection_ids": [], "scopes": ["read"]})


def test_a_wrapper_is_not_run_through_cmd_with_what_cmd_would_read(tmp_path):
    wrapper = tmp_path / "codex.cmd"
    wrapper.write_text("@echo off\r\nrem not an npm wrapper\r\n", encoding="utf-8")
    for special in ("a&b", "50%", "x|y", 'say "hi"', "a^b", "line\nbreak"):
        with pytest.raises(ValueError, match="AGENT_COMMAND_UNSAFE"):
            command_line(wrapper, ["mcp", "add", special])
    line = command_line(wrapper, ["mcp", "add", "memorive", "--", r"C:\Program Files\Memorive\Memorive.exe"])
    assert '/d /s /c "' in line and '"C:\\Program Files\\Memorive\\Memorive.exe"' in line
    program = tmp_path / "codex.exe"
    program.write_bytes(b"")
    assert command_line(program, ["mcp", "add", "a&b"]) == [str(program), "mcp", "add", "a&b"]
