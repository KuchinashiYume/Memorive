"""One-click access of the Agents on this computer (research/workspace/agent_connect.py).

The Agents here are small stand-ins in a folder that is the whole PATH of the test: a .cmd wrapper per program that
runs fake_agent.py with Python, which keeps the MCP servers it was told of in a file beside it. No real codex,
claude or dsh is run, and nothing under the user's home is read or written.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest
import yaml

from memorive.research.workspace import agent_connect
from memorive.research.workspace.agent_connect import AgentConnect, command_line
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
def agents(tmp_path, monkeypatch):
    """The folder of the stand-ins, made the only folder of PATH. Which programs it holds is the test's choice."""
    folder = tmp_path / "agents"
    folder.mkdir()
    (folder / "fake_agent.py").write_text(FAKE, encoding="utf-8")
    monkeypatch.setenv("PATH", str(folder))
    monkeypatch.delenv("FAKE_AGENT_FAIL", raising=False)

    def install(*programs):
        for program in programs:
            (folder / f"{program}.cmd").write_text(f'@"{sys.executable}" "%~dp0fake_agent.py" {program} %*\r\n', encoding="utf-8")
    install.folder = folder
    install.calls = lambda: [json.loads(l) for l in (folder / "calls.jsonl").read_text(encoding="utf-8").splitlines()] if (folder / "calls.jsonl").exists() else []
    install.servers = lambda program: json.loads((folder / f"{program}.json").read_text(encoding="utf-8")) if (folder / f"{program}.json").exists() else {}
    return install


@pytest.fixture
def ws(tmp_path):
    made = ResearchWorkspace(tmp_path / "ws", catalog=lambda: [])
    yield made
    made.close()


def call(ws, method, **p):
    return ws.call(method, p, desktop=True)


def rows(ws):
    return {r["agent"]: r for r in call(ws, "memo.agent_connections")["agents"]}


def clients(ws):
    return ws.store.list("developer_client")


def test_the_window_has_the_three_methods_of_the_module(ws):
    assert AGENT_CONNECT_METHODS == agent_connect.METHODS
    with pytest.raises(ValueError, match="METHOD_NOT_ALLOWED"):
        ws.call("memo.agent_connections", {})
    for p in ({}, {"agent": "gemini"}, {"agent": "codex", "projects": ["*"]}):
        with pytest.raises(ValueError, match="API_ARGUMENTS_INVALID"):
            ws.call("memo.agent_connect", p, desktop=True)


def test_an_agent_not_on_path_is_missing_and_is_not_connected(ws, agents):
    agents("claude")
    seen = rows(ws)
    assert [seen[a]["state"] for a in ("codex", "claude-code", "deepseek-harness")] == ["missing", "ready", "missing"]
    after = call(ws, "memo.agent_connect", agent="codex")
    assert (after["state"], after["error"]) == ("missing", "AGENT_NOT_INSTALLED") and clients(ws) == [] and agents.calls() == []


def test_codex_is_connected_with_a_read_access_to_every_project_and_disconnected(ws, agents):
    agents("codex")
    after = call(ws, "memo.agent_connect", agent="codex")
    [client] = clients(ws)
    assert (after["state"], after["error"], after["client_id"]) == ("connected", None, client["id"])
    assert (client["agent"], client["enabled"], client["projects"], client["scopes"]) == ("codex", True, ["*"], ["read", "events"])
    command = call(ws, "memo.developer_config", client_id=client["id"])["command"] + ["--mcp"]
    # An entry left from before goes first; the Agent is then given the command that runs Memorive for this access.
    assert agents.calls() == [["codex", "mcp", "remove", "memorive"], ["codex", "mcp", "add", "memorive", "--", *command]]
    assert agents.servers("codex") == {"memorive": command} and rows(ws)["codex"]["state"] == "connected"

    after = call(ws, "memo.agent_disconnect", agent="codex")
    assert (after["state"], after["error"]) == ("ready", None) and agents.servers("codex") == {}
    assert agents.calls()[-1] == ["codex", "mcp", "remove", "memorive"] and clients(ws)[0]["enabled"] is False


def test_claude_code_is_given_memorive_for_every_folder_and_connecting_again_keeps_one_access(ws, agents):
    agents("claude")
    first = call(ws, "memo.agent_connect", agent="claude-code")
    call(ws, "memo.agent_disconnect", agent="claude-code")
    again = call(ws, "memo.agent_connect", agent="claude-code")
    assert again["state"] == "connected" and again["client_id"] == first["client_id"] and len(clients(ws)) == 1
    adds = [c for c in agents.calls() if c[1:3] == ["mcp", "add"]]
    assert len(adds) == 2 and adds[0][:7] == ["claude", "mcp", "add", "--scope", "user", "memorive", "--"]
    assert list(agents.servers("claude")) == ["memorive"]


def test_an_access_the_agent_already_has_is_turned_on_as_it_was_set(ws, agents):
    agents("codex")
    kept = {"name": "My Codex", "enabled": False, "agent": "codex", "projects": ["default"], "connection_ids": [], "scopes": ["read", "events", "draft"]}
    mine = call(ws, "memo.developer_save", config=kept)
    after = call(ws, "memo.agent_connect", agent="codex")
    [client] = clients(ws)
    assert after["client_id"] == mine["id"] and {k: client[k] for k in kept} == dict(kept, enabled=True)


def test_a_failed_command_gives_its_reason_and_turns_a_new_access_off(ws, agents, monkeypatch):
    agents("codex")
    monkeypatch.setenv("FAKE_AGENT_FAIL", "1")
    after = call(ws, "memo.agent_connect", agent="codex")
    assert (after["state"], after["error"], after["detail"]) == ("ready", "AGENT_COMMAND_FAILED", "config is locked by another process")
    assert clients(ws)[0]["enabled"] is False and rows(ws)["codex"]["error"] == "AGENT_COMMAND_FAILED"
    monkeypatch.delenv("FAKE_AGENT_FAIL")
    assert call(ws, "memo.agent_connect", agent="codex")["error"] is None


def test_deepseek_harness_is_connected_here_and_given_its_settings_entry(ws, agents):
    agents("dsh")
    after = call(ws, "memo.agent_connect", agent="deepseek-harness")
    command = call(ws, "memo.developer_config", client_id=after["client_id"])["command"] + ["--mcp"]
    assert after["state"] == "connected" and after["manual"]["format"] == "yaml" and agents.calls() == []
    (row,), = (entry["insert"] for entry in yaml.safe_load(after["manual"]["text"]))
    assert [row["config"]["command"], *row["config"]["args"]] == command
    after = call(ws, "memo.agent_disconnect", agent="deepseek-harness")
    assert (after["state"], after["manual"]) == ("ready", None) and clients(ws)[0]["enabled"] is False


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
