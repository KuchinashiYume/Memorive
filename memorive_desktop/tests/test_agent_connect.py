"""The Agents on this computer and their accesses, a switch each (research/workspace/agent_connect.py), also switched from
the command line an Agent runs to connect itself (agent_entry.py).

The Agents here are stand-ins: a folder that is the whole PATH of the test, with a .cmd wrapper per program that runs
fake_agent.py with Python, which keeps the MCP servers it was told of in a file beside it; and a home folder of the
test in place of the user's, with its AppData folders (the account's folders known_folder gives), where the desktop
apps are "installed" and the config files and Skills of the Agents are written. No real Agent is run, and nothing under
the user's home is read or written.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
import yaml

from memorive.platform import windows_paths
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
    script = folder / "fake_agent.py"
    script.write_text(FAKE, encoding="utf-8")
    monkeypatch.setenv("FAKE_AGENT_PYTHON", sys.executable)
    monkeypatch.setenv("FAKE_AGENT_SCRIPT", str(script))
    monkeypatch.setenv("PATH", str(folder))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("LOCALAPPDATA", str(home / "AppData/Local"))
    monkeypatch.setenv("APPDATA", str(home / "AppData/Roaming"))
    account = {"LOCALAPPDATA": home / "AppData/Local", "APPDATA": home / "AppData/Roaming", "USERPROFILE": home}
    monkeypatch.setattr(windows_paths, "known_folder", account.get)
    monkeypatch.delenv("CODEX_HOME", raising=False)
    monkeypatch.delenv("FAKE_AGENT_FAIL", raising=False)
    assert agent_connect.home() == home and agent_connect.local() == home / "AppData/Local"

    class Here:
        def programs(self, *names, where=folder):
            where.mkdir(parents=True, exist_ok=True)
            for name in names:
                (where / f"{name}.cmd").write_text(f'@"%FAKE_AGENT_PYTHON%" "%FAKE_AGENT_SCRIPT%" {name} %*\n',
                                                   encoding="ascii", newline="\r\n")

        def homes(self, *names):
            for name in names:
                (home / name).mkdir(parents=True)

        def file(self, name, text):
            """A file of the home folder as the user or the Agent left it, in bytes as given."""
            path = home / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text.encode("utf-8"))
            return path

        def calls(self):
            log = folder / "calls.jsonl"
            return [json.loads(l) for l in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []

        def servers(self, name):
            state = folder / f"{name}.json"
            return json.loads(state.read_text(encoding="utf-8")) if state.exists() else {}

        def skill(self, skills):
            return (home / skills / "memo-research" / "SKILL.md").is_file()
    made = Here()
    made.home = home
    return made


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


def backups(ws, kind):
    folder = ws.store.root / kind
    return sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []


def test_the_window_has_the_five_methods_of_the_module(ws):
    assert AGENT_CONNECT_METHODS == agent_connect.METHODS and len(agent_connect.METHODS) == 5
    with pytest.raises(ValueError, match="METHOD_NOT_ALLOWED"):
        ws.call("memo.agent_detect", {})
    for method, p in (("memo.agent_detect", {"id": "codex"}), ("memo.agent_connected", {"id": "codex"}), ("memo.agent_connect", {}),
                      ("memo.agent_connect", {"agent": "codex"}), ("memo.agent_disconnect", {"id": 3}), ("memo.agent_add", {"id": "x"})):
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
    assert [r["name"] for r in rows] == ["Claude Code", "Grok Build", "Antigravity", "OpenCode"]
    assert all(r["found"] and not r["connected"] and r["client_id"] is None and r["form"] is None for r in rows)
    assert [r["command"] for r in rows] == [True, False, False, False] and here.calls() == []
    assert [r["file"] for r in rows] == [None, *(str(here.home / f) for f in (".cursor/mcp.json", ".gemini/config/mcp_config.json", ".config/opencode/opencode.json"))]
    assert call(ws, "memo.agent_connected")["agents"] == []


def test_codex_is_switched_on_with_card_access_to_projects_and_the_skill(ws, here):
    here.programs("codex")
    row = call(ws, "memo.agent_connect", id="codex")
    [access] = accesses(ws)
    assert (row["connected"], row["command"], row["file"], row["form"], row["error"], row["client_id"]) == (True, True, None, None, None, access["id"])
    assert (access["agent"], access["enabled"], access["projects"], access["scopes"]) == ("codex", True, ["*"], ["read", "events", "import", "automation", "model"])
    assert access["connection_ids"] == ["*"] and ws.developer.automation()["enabled"]
    command = command_of(ws, row)
    # An entry left from before goes first; the Agent is then given the command that runs Memorive for this access.
    assert here.calls() == [["codex", "mcp", "remove", "memorive"], ["codex", "mcp", "add", "memorive", "--", *command]]
    assert here.servers("codex") == {"memorive": command} and table(ws)["codex"]["connected"]
    assert here.skill(".codex/skills") and backups(ws, "skill_backups") == []
    assert call(ws, "memo.agent_connected")["agents"] == [{"id": "codex", "name": "Codex", "agent": "codex", "client_id": access["id"]}]

    row = call(ws, "memo.agent_disconnect", id="codex")
    assert (row["connected"], row["error"]) == (False, None) and here.servers("codex") == {}
    assert here.calls()[-1] == ["codex", "mcp", "remove", "memorive"] and accesses(ws)[0]["enabled"] is False
    # The Skill is taken out to the backups, not deleted.
    [kept] = backups(ws, "skill_backups")
    assert not here.skill(".codex/skills") and kept.endswith("-codex") and (ws.store.root / "skill_backups" / kept / "memo-research" / "SKILL.md").is_file()
    assert call(ws, "memo.agent_connected")["agents"] == []


def test_copilot_and_codebuddy_are_told_by_their_own_commands(ws, here):
    here.programs("copilot", "codebuddy")
    copilot, codebuddy = (call(ws, "memo.agent_connect", id=a) for a in ("github-copilot", "codebuddy"))
    assert copilot["connected"] and codebuddy["connected"] and copilot["command"] and codebuddy["command"]
    assert here.calls() == [["copilot", "mcp", "remove", "memorive"], ["copilot", "mcp", "add", "memorive", "--", *command_of(ws, copilot)],
                            ["codebuddy", "mcp", "remove", "memorive", "--scope", "user"],
                            ["codebuddy", "mcp", "add", "--scope", "user", "memorive", "--", *command_of(ws, codebuddy)]]
    assert here.skill(".copilot/skills") and here.skill(".codebuddy/skills")
    assert [a["id"] for a in call(ws, "memo.agent_connected")["agents"]] == ["github-copilot", "codebuddy"]


def test_an_agent_without_its_command_here_has_the_entry_written_into_its_config_file(ws, here):
    here.programs("antigravity")   # the editor's launcher: found, but it takes no mcp command
    row = call(ws, "memo.agent_connect", id="antigravity")
    config = here.home / ".gemini/config/mcp_config.json"
    assert (row["connected"], row["command"], row["file"], row["form"]) == (True, False, str(config), None) and here.calls() == []
    told = json.loads(config.read_text(encoding="utf-8"))["mcpServers"]["memorive"]
    assert [told["command"], *told["args"]] == command_of(ws, row) and here.skill(".gemini/config/skills")
    assert backups(ws, "agent_config_backups") == []   # the file was not there before
    assert not call(ws, "memo.agent_disconnect", id="antigravity")["connected"]
    assert json.loads(config.read_text(encoding="utf-8")) == {"mcpServers": {}} and len(backups(ws, "agent_config_backups")) == 1

    # With its CLI on PATH, Antigravity is told by `agy mcp add`, which writes that file itself.
    here.programs("agy")
    row = call(ws, "memo.agent_connect", id="antigravity")
    assert (row["connected"], row["command"], row["file"]) == (True, True, None)
    assert here.calls() == [["agy", "mcp", "remove", "memorive"], ["agy", "mcp", "add", "memorive", "--", *command_of(ws, row)]]
    assert not call(ws, "memo.agent_disconnect", id="antigravity")["connected"] and here.servers("agy") == {}


def test_only_memorives_entry_of_a_config_file_is_written_or_taken_out_and_the_file_is_backed_up_first(ws, here):
    here.homes(".cursor")
    config = here.home / ".cursor/mcp.json"
    before = '{\n  "mcpServers": {"notes": {"command": "notes-mcp", "args": []}},\n  "theme": "dark"\n}\n'
    config.write_text(before, encoding="utf-8")
    row = call(ws, "memo.agent_connect", id="cursor")
    assert (row["name"], row["connected"], row["file"]) == ("Grok Build", True, str(config))
    written = json.loads(config.read_text(encoding="utf-8"))
    assert written["theme"] == "dark" and list(written["mcpServers"]) == ["notes", "memorive"]
    assert written["mcpServers"]["memorive"] == {"command": command_of(ws, row)[0], "args": command_of(ws, row)[1:]}
    [first] = backups(ws, "agent_config_backups")
    assert first.endswith("-cursor") and (ws.store.root / "agent_config_backups" / first / "mcp.json").read_text(encoding="utf-8") == before
    # Switched on again with the same entry: nothing is written and no backup made, nor of the Skill already there.
    call(ws, "memo.agent_connect", id="cursor")
    assert len(backups(ws, "agent_config_backups")) == 1 and backups(ws, "skill_backups") == [] and here.skill(".cursor/skills")
    call(ws, "memo.agent_disconnect", id="cursor")
    assert json.loads(config.read_text(encoding="utf-8")) == json.loads(before) and len(backups(ws, "agent_config_backups")) == 2


def test_the_config_files_of_copilot_codebuddy_and_opencode_have_their_own_entries(ws, here):
    here.homes(".copilot", ".codebuddy", ".config/opencode")
    (here.home / ".codebuddy/mcp.json").write_text('{"mcpServers": {}}', encoding="utf-8")   # its older file, still read first
    rows = {a: call(ws, "memo.agent_connect", id=a) for a in ("github-copilot", "codebuddy", "opencode")}
    assert [r["file"] for r in rows.values()] == [str(here.home / f) for f in (".copilot/mcp-config.json", ".codebuddy/mcp.json", ".config/opencode/opencode.json")]
    entries = [json.loads((here.home / f).read_text(encoding="utf-8")) for f in (".copilot/mcp-config.json", ".codebuddy/mcp.json", ".config/opencode/opencode.json")]
    (program, *copilot), (_, *codebuddy), opencode = (command_of(ws, r) for r in rows.values())
    assert entries[0]["mcpServers"]["memorive"] == {"type": "local", "command": program, "args": copilot, "tools": ["*"]}
    assert entries[1]["mcpServers"]["memorive"] == {"type": "stdio", "command": program, "args": codebuddy}
    assert entries[2] == {"mcp": {"servers": {"memorive": {"type": "local", "command": opencode}}}}
    assert not (here.home / ".codebuddy/.mcp.json").exists() and here.calls() == []


def test_a_config_file_that_is_not_plain_json_is_left_as_it_is(ws, here):
    here.homes(".config/opencode")
    config = here.home / ".config/opencode/opencode.jsonc"
    before = '{\n  // my servers\n  "mcp": {"servers": {}},\n}\n'
    config.write_text(before, encoding="utf-8")
    row = call(ws, "memo.agent_connect", id="opencode")
    assert (row["connected"], row["error"], row["file"]) == (False, "AGENT_CONFIG_FAILED", str(config)) and row["detail"].startswith("opencode.jsonc:")
    assert config.read_text(encoding="utf-8") == before and accesses(ws)[0]["enabled"] is False
    assert not here.skill(".config/opencode/skills") and backups(ws, "agent_config_backups") == []


def test_claude_code_is_given_memorive_in_every_folder_and_switching_again_keeps_one_access(ws, here):
    here.programs("claude")
    first = call(ws, "memo.agent_connect", id="claude-code")
    call(ws, "memo.agent_disconnect", id="claude-code")
    again = call(ws, "memo.agent_connect", id="claude-code")
    assert again["connected"] and again["client_id"] == first["client_id"] and len(accesses(ws)) == 1
    adds = [c for c in here.calls() if c[1:3] == ["mcp", "add"]]
    assert len(adds) == 2 and adds[0][:7] == ["claude", "mcp", "add", "--scope", "user", "memorive", "--"]
    assert list(here.servers("claude")) == ["memorive"] and here.skill(".claude/skills")


def test_an_agent_with_neither_command_nor_file_is_switched_on_here_and_given_its_entry(ws, here):
    here.programs("dsh")   # DeepSeek Harness's command, with no profile of it yet: there is no patch file to write
    dsh = call(ws, "memo.agent_connect", id="deepseek-harness")
    (entry,), = (e["insert"] for e in yaml.safe_load(dsh["form"]["text"]))
    assert dsh["connected"] and not dsh["command"] and dsh["file"] is None and not dsh["desktop"]
    assert dsh["form"]["file"] == "~/.dsh/profiles/desktop/cordis.patch.yml"
    assert [entry["config"]["command"], *entry["config"]["args"]] == command_of(ws, dsh) and here.skill(".dsh/skills")
    assert here.calls() == []
    off = call(ws, "memo.agent_disconnect", id="deepseek-harness")
    assert (off["connected"], off["form"]) == (False, None) and here.calls() == [] and not here.skill(".dsh/skills")


# -- the desktop apps --

def js(loader, node):
    return ("js", loader.construct_scalar(node))


class Patches(yaml.SafeLoader):
    """DeepSeek Harness's patch files, with their `!!js` expressions."""


Patches.add_constructor("tag:yaml.org,2002:js", js)


def test_desktop_apps_are_found_without_their_command_lines_and_their_rows_say_so(ws, here):
    local = here.home / "AppData/Local"
    for folder in ("Packages/OpenAI.Codex_2p2nqsd0c76g0", "Claude-Data/claude_pzs8sxrjxfjjc", "Programs/antigravity"):
        (local / folder).mkdir(parents=True)
    (local / "Programs/antigravity/Antigravity.exe").write_bytes(b"")
    here.homes(".dsh/profiles/desktop")
    rows = call(ws, "memo.agent_detect")["agents"]
    assert [r["id"] for r in rows] == ["codex", "antigravity", "deepseek-harness", "claude-desktop"]
    assert [r["name"] for r in rows][-1] == "Claude Desktop"
    assert all(r["found"] and r["desktop"] and not r["command"] and not r["connected"] for r in rows)
    assert [r["file"] for r in rows] == [str(p) for p in (here.home / ".codex/config.toml", here.home / ".gemini/config/mcp_config.json",
                                                         here.home / ".dsh/profiles/desktop/cordis.patch.yml",
                                                         local / "Claude-Data/claude_pzs8sxrjxfjjc/claude_desktop_config.json")]
    # The Claude app's copy of Claude Code, which its Code tab runs, is Claude Code's command.
    here.programs("claude", where=local / "Claude-Data/claude_pzs8sxrjxfjjc/claude-code/2.1.335/b4d854cb6e07")
    code = table(ws)["claude-code"]
    assert code["found"] and code["desktop"] and code["command"] and here.calls() == []


def test_the_packaged_memorive_finds_the_desktop_apps_in_the_accounts_folders(ws, here, monkeypatch, tmp_path):
    """The installed and the portable Memorive set LOCALAPPDATA and APPDATA to their own data folder."""
    data = tmp_path / "memorive-data"
    monkeypatch.setenv("LOCALAPPDATA", str(data / "localappdata"))
    monkeypatch.setenv("APPDATA", str(data / "appdata"))
    local = here.home / "AppData/Local"
    for folder in ("Packages/OpenAI.Codex_2p2nqsd0c76g0", "Claude-Data/claude_pzs8sxrjxfjjc", "Programs/antigravity"):
        (local / folder).mkdir(parents=True)
    (local / "Programs/antigravity/Antigravity.exe").write_bytes(b"")
    here.programs("claude", where=local / "Claude-Data/claude_pzs8sxrjxfjjc/claude-code/2.1.335/b4d854cb6e07")
    rows = table(ws)
    assert all(rows[a]["desktop"] for a in ("codex", "claude-code", "antigravity", "claude-desktop")) and rows["claude-code"]["command"]
    row = call(ws, "memo.agent_connect", id="claude-desktop")
    config = local / "Claude-Data/claude_pzs8sxrjxfjjc/claude_desktop_config.json"
    assert (row["connected"], row["file"]) == (True, str(config))
    assert json.loads(config.read_text(encoding="utf-8"))["mcpServers"]["memorive"]["args"] == command_of(ws, row)[1:]
    assert not data.exists()


def test_codex_desktop_alone_has_its_table_written_into_the_config_toml_it_shares_with_the_cli(ws, here):
    (here.home / "AppData/Local/Packages/OpenAI.Codex_2p2nqsd0c76g0").mkdir(parents=True)
    before = ('model = "gpt"\r\n\r\n[mcp_servers.node_repl]\r\ncommand = "node"\r\n\r\n[mcp_servers.memorive]\r\ncommand = "old.exe"\r\n'
              '[mcp_servers.memorive.env]\r\nKEY = "x"\r\n\r\n[desktop]\r\ntheme = "dark"\r\n')
    config = here.file(".codex/config.toml", before)
    row = call(ws, "memo.agent_connect", id="codex")
    assert (row["connected"], row["command"], row["file"], row["form"]) == (True, False, str(config), None) and here.calls() == []
    written = config.read_bytes().decode("utf-8")
    parsed = tomllib.loads(written)
    # Memorive's tables are the new one alone; every other line is there as it was, with the file's line endings.
    assert parsed["mcp_servers"]["memorive"] == {"command": command_of(ws, row)[0], "args": command_of(ws, row)[1:]}
    assert parsed["mcp_servers"]["node_repl"] == {"command": "node"} and parsed["desktop"] == {"theme": "dark"} and parsed["model"] == "gpt"
    assert "\n" not in written.replace("\r\n", "") and written.startswith('model = "gpt"\r\n\r\n[mcp_servers.node_repl]\r\ncommand = "node"\r\n')
    [kept] = backups(ws, "agent_config_backups")
    assert (ws.store.root / "agent_config_backups" / kept / "config.toml").read_bytes() == before.encode() and here.skill(".codex/skills")
    call(ws, "memo.agent_disconnect", id="codex")
    after = config.read_bytes().decode("utf-8")
    assert "memorive" not in tomllib.loads(after)["mcp_servers"] and after == before.replace(
        '[mcp_servers.memorive]\r\ncommand = "old.exe"\r\n[mcp_servers.memorive.env]\r\nKEY = "x"\r\n\r\n', "")


def test_the_comments_after_memorives_tables_in_config_toml_stay_for_what_follows(ws, here):
    here.homes(".codex")
    before = ('model = "gpt"\n\n[mcp_servers.memorive]\ncommand = "old.exe"\n\n# my desktop prefs\n[desktop]\ntheme = "dark"\n\n'
              '[mcp_servers.memorive.env]\nKEY = "x"\n\n# the end of my file\n')
    config = here.file(".codex/config.toml", before)
    mine = 'model = "gpt"\n\n# my desktop prefs\n[desktop]\ntheme = "dark"\n\n# the end of my file\n'
    row = call(ws, "memo.agent_connect", id="codex")
    program, *arguments = command_of(ws, row)
    table_now = f"[mcp_servers.memorive]\ncommand = {json.dumps(program, ensure_ascii=False)}\nargs = {json.dumps(arguments, ensure_ascii=False)}\n"
    assert config.read_text(encoding="utf-8") == mine + table_now
    call(ws, "memo.agent_disconnect", id="codex")
    assert config.read_text(encoding="utf-8") == mine


@pytest.mark.parametrize("before", ['[mcp_servers]\nmemorive = { command = "mine.exe" }\n',
                                    '[notes]\ntext = """\n[mcp_servers.memorive]\nmy line\n[my other line]\n"""\n'])
def test_a_codex_config_that_would_read_otherwise_after_the_change_is_left_as_it_is(ws, here, before):
    here.homes(".codex")
    config = here.file(".codex/config.toml", before)
    row = call(ws, "memo.agent_connect", id="codex")
    assert (row["connected"], row["error"]) == (False, "AGENT_CONFIG_FAILED") and row["detail"].startswith("config.toml:")
    assert config.read_text(encoding="utf-8") == before and backups(ws, "agent_config_backups") == []


def test_the_claude_apps_chat_has_memorive_in_its_own_config_and_no_skill(ws, here):
    local, roaming = here.home / "AppData/Local", here.home / "AppData/Roaming"
    (roaming / "Claude").mkdir(parents=True)   # the older installer's folder, after the Store app's in the app's order
    folder = local / "Claude-Data/claude_pzs8sxrjxfjjc"
    before = '{\n  "preferences": {"sidebarMode": "chat"},\n  "coworkUserFilesPath": "D:\\\\work"\n}\n'
    config = here.file(str(folder.relative_to(here.home) / "claude_desktop_config.json"), before)
    row = call(ws, "memo.agent_connect", id="claude-desktop")
    assert (row["name"], row["connected"], row["file"], row["form"]) == ("Claude Desktop", True, str(config), None)
    written = json.loads(config.read_text(encoding="utf-8"))
    assert written["mcpServers"] == {"memorive": {"command": command_of(ws, row)[0], "args": command_of(ws, row)[1:]}}
    assert {k: v for k, v in written.items() if k != "mcpServers"} == json.loads(before)
    assert not (roaming / "Claude/claude_desktop_config.json").exists() and not (here.home / ".claude").exists()
    assert backups(ws, "skill_backups") == [] and len(backups(ws, "agent_config_backups")) == 1
    assert call(ws, "memo.agent_connected")["agents"] == [{"id": "claude-desktop", "name": "Claude Desktop", "agent": "claude-desktop", "client_id": row["client_id"]}]
    assert call(ws, "memo.agent_add", name="claude desktop")["id"] == "claude-desktop" and len(accesses(ws)) == 1
    off = call(ws, "memo.agent_disconnect", id="claude-desktop")
    assert (off["connected"], off["error"]) == (False, None) and json.loads(config.read_text(encoding="utf-8")) == dict(json.loads(before), mcpServers={})


def test_the_claude_apps_data_folder_is_the_first_of_its_folders_that_is_there(ws, here):
    """The app's order: the Store app's Claude-Data folder (one per package), which it uses whenever it is there,
    whatever the older ones hold; the older installer's; the older Store app's."""
    here.file("AppData/Local/Packages/Claude_pzs8sxrjxfjjc/LocalCache/Roaming/Claude/claude_desktop_config.json", "{}")
    (here.home / "AppData/Roaming/Claude").mkdir(parents=True)
    assert table(ws)["claude-desktop"]["file"] == str(here.home / "AppData/Roaming/Claude/claude_desktop_config.json")
    here.file("AppData/Roaming/Claude/claude_desktop_config.json", "{}")
    for package in ("anthropicpbc.claude_fnn82j28hfe8t", "claude_pzs8sxrjxfjjc"):
        folder = here.home / "AppData/Local/Claude-Data" / package
        folder.mkdir(parents=True)
        assert table(ws)["claude-desktop"]["file"] == str(folder / "claude_desktop_config.json")


def test_claude_code_without_its_cli_is_told_by_the_claude_apps_own_copy(ws, here):
    builds = here.home / "AppData/Local/Claude-Data/claude_pzs8sxrjxfjjc/claude-code"
    here.programs("claude", where=builds / "2.1.335/b4d854cb6e07")
    row = call(ws, "memo.agent_connect", id="claude-code")
    assert (row["connected"], row["command"], row["desktop"]) == (True, True, True)
    assert here.calls()[-1] == ["claude", "mcp", "add", "--scope", "user", "memorive", "--", *command_of(ws, row)]
    assert list(here.servers("claude")) == ["memorive"] and here.skill(".claude/skills")


def test_deepseek_harness_profiles_have_memorives_patch_and_keep_their_own(ws, here):
    here.homes(".dsh/profiles/desktop", ".dsh/profiles/headless")
    before = ('# Your patch layer for this dsh profile\r\n- id: ui-chat\r\n  name: "@deepseek-ai/dsh-client-ui-chat"\r\n'
              '  config:\r\n    transcriptView: standard\r\n- id: agent-default-model\r\n  config:\r\n    model: !!js "env.MODEL"\r\n')
    desktop = here.file(".dsh/profiles/desktop/cordis.patch.yml", before)
    headless = here.home / ".dsh/profiles/headless/cordis.patch.yml"
    row = call(ws, "memo.agent_connect", id="deepseek-harness")
    assert (row["connected"], row["command"], row["file"], row["form"], row["desktop"]) == (True, False, str(desktop), None, True)
    program, *arguments = command_of(ws, row)
    ours = {"insert": [{"id": "mcp-memorive", "name": "@deepseek-ai/dsh-mcp-client",
                        "config": {"serverName": "memorive", "transport": "stdio", "command": program, "args": arguments}}]}
    mine = yaml.load(before, Loader=Patches)
    assert yaml.load(desktop.read_bytes(), Loader=Patches) == [*mine, ours] and desktop.read_bytes().startswith(before.encode())
    assert yaml.load(headless.read_bytes(), Loader=Patches) == [ours] and here.skill(".dsh/skills")
    assert [b.rsplit("-", 1)[-1] for b in backups(ws, "agent_config_backups")] == ["desktop"]   # the headless file was new
    call(ws, "memo.agent_connect", id="deepseek-harness")   # on again: the same patch, nothing written
    assert len(backups(ws, "agent_config_backups")) == 1
    call(ws, "memo.agent_disconnect", id="deepseek-harness")
    assert desktop.read_bytes() == before.encode() and yaml.load(headless.read_bytes(), Loader=Patches) is None


def test_the_comments_after_memorives_patch_stay_for_the_patch_that_follows(ws, here):
    here.homes(".dsh/profiles/desktop")
    old = ("- insert:\n    - id: mcp-memorive\n      name: '@deepseek-ai/dsh-mcp-client'\n      config:\n        serverName: memorive\n"
           '        transport: stdio\n        command: "old.exe"\n        args: []\n')
    before = ("- id: ui-chat\n  config:\n    transcriptView: standard\n" + old +
              '\n# my model, from the environment\n- id: agent-default-model\n  config:\n    model: !!js "env.MODEL"\n')
    desktop = here.file(".dsh/profiles/desktop/cordis.patch.yml", before)
    row = call(ws, "memo.agent_connect", id="deepseek-harness")
    assert row["connected"] and desktop.read_text(encoding="utf-8").startswith(before.replace(old + "\n", ""))
    call(ws, "memo.agent_disconnect", id="deepseek-harness")
    assert desktop.read_text(encoding="utf-8") == before.replace(old + "\n", "")


def test_a_patch_file_with_memorives_client_among_other_entries_is_left_as_it_is(ws, here):
    here.homes(".dsh/profiles/desktop")
    before = "- insert:\n    - id: mcp-memorive\n      name: '@deepseek-ai/dsh-mcp-client'\n    - id: my-tool\n      name: my-tool\n"
    desktop = here.file(".dsh/profiles/desktop/cordis.patch.yml", before)
    row = call(ws, "memo.agent_connect", id="deepseek-harness")
    assert (row["connected"], row["error"]) == (False, "AGENT_CONFIG_FAILED") and "other entries" in row["detail"]
    assert desktop.read_text(encoding="utf-8") == before and backups(ws, "agent_config_backups") == []


def test_the_empty_config_file_the_antigravity_app_makes_has_no_servers(ws, here):
    (here.home / "AppData/Local/Programs/antigravity").mkdir(parents=True)
    (here.home / "AppData/Local/Programs/antigravity/Antigravity.exe").write_bytes(b"")
    config = here.file(".gemini/config/mcp_config.json", "")
    row = call(ws, "memo.agent_connect", id="antigravity")
    assert (row["connected"], row["error"], row["desktop"]) == (True, None, True)
    assert json.loads(config.read_text(encoding="utf-8"))["mcpServers"]["memorive"]["args"] == command_of(ws, row)[1:]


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


def test_a_failed_step_gives_its_reason_and_undoes_the_others(ws, here, monkeypatch, tmp_path):
    here.programs("codex")
    monkeypatch.setenv("FAKE_AGENT_FAIL", "1")
    row = call(ws, "memo.agent_connect", id="codex")
    assert (row["connected"], row["error"], row["detail"]) == (False, "AGENT_COMMAND_FAILED", "config is locked by another process")
    assert accesses(ws)[0]["enabled"] is False and table(ws)["codex"]["error"] is None and not here.skill(".codex/skills")
    monkeypatch.delenv("FAKE_AGENT_FAIL")
    assert call(ws, "memo.agent_connect", id="codex")["connected"]
    call(ws, "memo.agent_disconnect", id="codex")
    # A Skill that cannot be installed takes the entry out again and turns the access off.
    monkeypatch.setattr(agent_connect, "developer_folder", lambda: tmp_path / "nothing" / "developer")
    row = call(ws, "memo.agent_connect", id="codex")
    assert (row["connected"], row["error"]) == (False, "SKILL_INSTALL_FAILED") and here.servers("codex") == {}
    assert accesses(ws)[0]["enabled"] is False


def test_an_agent_already_on_whose_switch_fails_again_is_turned_off(ws, here, monkeypatch):
    here.programs("codex")
    assert call(ws, "memo.agent_connect", id="codex")["connected"]
    # Adding by the name of an Agent that is on switches it on again: its entry is taken out before the new one goes in.
    monkeypatch.setenv("FAKE_AGENT_FAIL", "1")
    row = call(ws, "memo.agent_add", name="Codex")
    assert (row["connected"], row["error"]) == (False, "AGENT_COMMAND_FAILED") and here.servers("codex") == {}
    assert accesses(ws)[0]["enabled"] is False and not table(ws)["codex"]["connected"]
    assert call(ws, "memo.agent_connected")["agents"] == []


def test_an_agent_found_nowhere_is_added_by_its_name(ws, here):
    row = call(ws, "memo.agent_add", name="  Lab Agent ")
    [access] = accesses(ws)
    told = json.loads(row["form"]["text"])["mcpServers"]["memorive"]
    assert (row["id"], row["agent"], row["name"], row["found"], row["connected"], row["file"]) == (access["id"], "", "Lab Agent", False, True, None)
    assert (access["projects"], access["scopes"]) == (["*"], ["read", "events", "import", "automation", "model"]) and [told["command"], *told["args"]] == command_of(ws, row)
    assert call(ws, "memo.agent_connected")["agents"] == [{"id": row["id"], "name": "Lab Agent", "agent": "", "client_id": row["id"]}]
    assert not call(ws, "memo.agent_disconnect", id=row["id"])["connected"]
    # The same name again switches that row on; the name of an Agent this program knows, or its old name, is that Agent's row.
    assert call(ws, "memo.agent_add", name="lab agent")["id"] == row["id"] and len(accesses(ws)) == 1
    grok = call(ws, "memo.agent_add", name="Cursor")
    assert (grok["id"], grok["name"], grok["connected"]) == ("cursor", "Grok Build", True)
    assert call(ws, "memo.agent_add", name="grok build")["id"] == "cursor"
    assert [r["id"] for r in call(ws, "memo.agent_detect")["agents"]] == ["cursor", row["id"]]
    assert [a["id"] for a in call(ws, "memo.agent_connected")["agents"]] == ["cursor", row["id"]]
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


ENTRY = Path(__file__).resolve().parents[1] / "source/memorive/research/workspace/agent_entry.py"


def entry(ws, *options):
    """agent_entry.py as an Agent runs it when the user tells it to connect itself (Memorive.exe --memo-agent ...),
    in this test's PATH, home folder and account folders."""
    account = {name: str(windows_paths.known_folder(name)) for name in ("LOCALAPPDATA", "APPDATA", "USERPROFILE")}
    child = ("import runpy, sys\nfrom pathlib import Path\n"
             f"sys.path.insert(0, {str(ENTRY.parents[3])!r})\n"
             "import memorive.platform.windows_paths as windows_paths\n"
             f"windows_paths.known_folder = lambda name: Path({account!r}[name])\n"
             f"sys.argv = [{str(ENTRY)!r}, '--workspace', {str(ws.store.root)!r}, *{list(options)!r}]\n"
             f"runpy.run_path({str(ENTRY)!r}, run_name='__main__')\n")
    return subprocess.run([sys.executable, "-X", "utf8", "-c", child],
                          capture_output=True, encoding="utf-8", timeout=120, env=dict(os.environ, PYTHONUTF8="1"))


def test_an_agent_connects_itself_from_the_command_line_as_its_switch_does(ws, here):
    here.programs("codex")
    refused = entry(ws, "--agent-connect", "my-agent")   # only an Agent of the table
    assert refused.returncode == 2 and "my-agent" in refused.stderr and accesses(ws) == [] and here.calls() == []
    done = entry(ws, "--agent-connect", "codex")
    assert done.returncode == 0, done.stderr
    row = json.loads(done.stdout)
    [access] = accesses(ws)
    assert (row["connected"], row["error"], row["client_id"]) == (True, None, access["id"])
    assert (access["agent"], access["enabled"], access["projects"], access["scopes"]) == ("codex", True, ["*"], ["read", "events", "import", "automation", "model"])
    # The Agent starts Memorive as this access; the settings page shows the switch on.
    assert here.servers("codex")["memorive"][-3:] == ["--client", access["id"], "--mcp"] and here.skill(".codex/skills")
    assert table(ws)["codex"]["connected"]
    assert [(r["id"], r["connected"]) for r in json.loads(entry(ws, "--agent-detect").stdout)["agents"]] == [("codex", True)]
    off = json.loads(entry(ws, "--agent-disconnect", "codex").stdout)
    assert not off["connected"] and here.servers("codex") == {} and not table(ws)["codex"]["connected"]
