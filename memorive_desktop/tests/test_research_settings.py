"""The settings page of research chat and connections as one document (research/workspace/research_settings.py), and the forms in which an
external access is told to an agent (agent_forms.py).
"""
from __future__ import annotations

import copy
import json
import tomllib

import pytest
import yaml

from memorive.research.workspace.agent_forms import AGENTS, forms
from memorive.research.workspace.developer_api import ACCESS_PRESETS, SCOPES
from memorive.research.workspace.research_settings import ANSWER_PRESETS
from memorive.research.workspace.service import ResearchWorkspace

CLIENT = {"name": "Codex", "enabled": True, "agent": "codex", "projects": ["default"], "connection_ids": [], "scopes": ["read"]}


@pytest.fixture
def told():
    return []


@pytest.fixture
def ws(tmp_path, told):
    interest = {"on": False}

    def interest_set(value):
        told.append(value)
        interest["on"] = value
    made = ResearchWorkspace(tmp_path / "ws", catalog=lambda: [], interest_get=lambda: interest["on"], interest_set=interest_set)
    yield made
    made.close()


def read(ws):
    return ws.call("memo.research_settings", desktop=True)


def save(ws, seen, config):
    return ws.call("memo.research_settings_save", {"config": config, "revision": seen["revision"]}, desktop=True)


def changed(seen, **parts):
    """The document of seen with parts changed: part={key: value}, or clients=[...]."""
    config = copy.deepcopy(seen["config"])
    for part, value in parts.items():
        config[part] = value if part == "clients" else {**config[part], **value}
    return config


def test_everything_is_read_changed_and_read_again(ws, told):
    seen = read(ws)
    assert seen["config"]["automation"]["enabled"] is True
    assert seen["schema_version"] == "MemoResearchSettings-v1" and seen["config"]["clients"] == []
    after = save(ws, seen, changed(seen, conversation={"context_chars": 64000, "use_recent_interests": True}, agent={"agent": "claude-code"},
                                   automation={"enabled": False}, clients=[CLIENT]))
    config = after["config"]
    assert (config["conversation"]["context_chars"], config["conversation"]["use_recent_interests"], config["agent"]["agent"]) == (64000, True, "claude-code")
    assert config["automation"] == {"enabled": False, "max_queued": 20} and told == [True]
    identity = config["clients"][0]["id"]
    assert config["clients"] == [dict(CLIENT, id=identity)] and read(ws) == after
    assert after["names"]["projects"]["default"] and json.dumps(after)


def test_a_document_without_the_agent_of_earlier_versions_keeps_it(ws, told):
    # The page no longer shows the hand-off agent of earlier versions; a document without it leaves it as it is.
    seen = save(ws, read(ws), changed(read(ws), agent={"agent": "claude-code"}))
    config = {k: v for k, v in changed(seen, conversation={"context_chars": 64000}).items() if k != "agent"}
    after = save(ws, seen, config)
    assert after["config"]["agent"] == seen["config"]["agent"] and after["config"]["conversation"]["context_chars"] == 64000


def test_saving_what_was_read_writes_nothing(ws, told):
    seen = read(ws)
    seen = save(ws, seen, changed(seen, clients=[CLIENT]))
    assert save(ws, seen, seen["config"])["revision"] == seen["revision"] and told == []


@pytest.mark.parametrize("parts, code", [
    ({"clients": [dict(CLIENT, scopes=["everything"])]}, "CLIENT_SCOPE_INVALID"),
    ({"clients": [dict(CLIENT, projects=["missing"])]}, "PROJECT_NOT_FOUND"),
    ({"clients": [dict(CLIENT, agent="somebody")]}, "CLIENT_SETTINGS_INVALID"),
    ({"clients": [{k: v for k, v in CLIENT.items() if k != "scopes"}]}, "RESEARCH_SETTINGS_INVALID"),
    ({"clients": [dict(CLIENT, id="client_missing")]}, "CLIENT_NOT_FOUND"),
    ({"clients": [dict(CLIENT, id=["x"])]}, "RESEARCH_SETTINGS_INVALID"),
    ({"clients": [dict(CLIENT, token="x")]}, "RESEARCH_SETTINGS_INVALID"),
    ({"automation": {"max_queued": 0}}, "AUTOMATION_SETTINGS_INVALID"),
    ({"conversation": {"context_chars": 100}}, "CONTEXT_BUDGET_INVALID"),
    ({"conversation": {"default_project": "missing"}}, "PROJECT_NOT_FOUND"),
    ({"conversation": {"default_project": ["x"]}}, "PROJECT_NOT_FOUND"),
    ({"conversation": {"profile_ref": "missing"}}, "CHAT_MODEL_UNAVAILABLE"),
    ({"conversation": {"more": 1}}, "RESEARCH_SETTINGS_INVALID"),
    ({"agent": {"agent": "missing"}}, "AGENT_INVALID"),
    ({"agent": {"agent": ["x"]}}, "AGENT_INVALID"),
])
def test_one_fault_and_nothing_is_written(ws, told, parts, code):
    seen = read(ws)
    seen = save(ws, seen, changed(seen, clients=[CLIENT]))
    mine = seen["config"]["clients"][0]
    all_else = {"conversation": {"context_chars": 64000, "use_recent_interests": True}, "automation": {"enabled": not seen["config"]["automation"]["enabled"]}, "clients": [dict(mine, name="New")]}
    for part, value in parts.items():
        all_else[part] = [*all_else[part], *value] if part == "clients" else {**all_else.get(part, {}), **value}
    with pytest.raises(ValueError, match=code):
        save(ws, seen, changed(seen, **all_else))
    assert read(ws) == seen and told == []


def test_what_was_changed_elsewhere_is_not_overwritten(ws):
    seen = read(ws)
    seen = save(ws, seen, changed(seen, clients=[CLIENT]))
    mine = seen["config"]["clients"][0]
    current = ws.store.get("developer_client", mine["id"])
    ws.developer.save({k: v for k, v in mine.items() if k != "id"} | {"enabled": False}, mine["id"], current["revision"])
    ws.developer.save(dict(CLIENT, name="Made elsewhere"))
    original = seen["config"]["automation"]
    for clients in ([dict(mine, name="Mine")], []):
        with pytest.raises(ValueError, match="REVISION_CONFLICT"):
            save(ws, seen, changed(seen, clients=clients, automation={"enabled": not original["enabled"]}))
        assert read(ws)["config"]["automation"] == original
    # What the page did not know of stays.
    fresh = read(ws)
    only = [c for c in fresh["config"]["clients"] if c["id"] == mine["id"]]
    del fresh["revision"]["clients"][next(c["id"] for c in fresh["config"]["clients"] if c["id"] != mine["id"])]
    assert {c["name"] for c in save(ws, fresh, changed(fresh, clients=only))["config"]["clients"]} == {"Codex", "Made elsewhere"}


def test_recent_interests_changed_elsewhere_stay(ws, told):
    seen = read(ws)
    ws.settings_save({"use_recent_interests": True}, ws.store.get("settings", "default")["revision"])
    fresh = read(ws)
    assert fresh["config"]["conversation"]["use_recent_interests"] and told == [True]
    # As the other page does it: only the settings service is told, the revision here stays.
    ws.interest_set(False)
    for config in (changed(fresh, clients=[CLIENT]), changed(seen, clients=[CLIENT])):
        with pytest.raises(ValueError, match="REVISION_CONFLICT"):
            save(ws, fresh, config)
    assert told == [True, False] and read(ws)["config"]["clients"] == [] and not read(ws)["config"]["conversation"]["use_recent_interests"]


def test_the_list_of_models_is_not_asked_while_the_database_is_held(ws):
    held = []

    def catalog():
        with ws.store.tx():  # a writer elsewhere; would wait for the lock for 15 seconds
            held.append(True)
        return []
    ws.catalog = catalog
    seen = read(ws)
    with pytest.raises(ValueError, match="CHAT_MODEL_UNAVAILABLE"):
        save(ws, seen, changed(seen, conversation={"profile_ref": "missing"}, clients=[CLIENT]))
    assert held


def test_a_client_left_out_is_deleted_and_its_agent_is_told(ws):
    seen = read(ws)
    seen = save(ws, seen, changed(seen, clients=[CLIENT, dict(CLIENT, name="Second")]))
    gone, kept = seen["config"]["clients"]
    seen = save(ws, seen, changed(seen, clients=[kept]))
    assert [c["id"] for c in seen["config"]["clients"]] == [kept["id"]]
    with pytest.raises(ValueError, match="CLIENT_DISABLED_OR_UNKNOWN"):
        ws.developer.call(gone["id"], "memo.projects")
    with pytest.raises(ValueError, match="REVISION_CONFLICT"):
        ws.call("memo.developer_delete", {"client_id": kept["id"], "expected_revision": 9}, desktop=True)
    ws.call("memo.developer_delete", {"client_id": kept["id"], "expected_revision": seen["revision"]["clients"][kept["id"]]}, desktop=True)
    assert read(ws)["config"]["clients"] == []


def test_a_save_that_does_not_name_the_agent_keeps_it(ws):
    made = ws.developer.save(CLIENT)
    config = {k: v for k, v in CLIENT.items() if k != "agent"}
    assert ws.developer.save(dict(config, name="Renamed"), made["id"], made["revision"])["agent"] == "codex"
    assert ws.developer.save(config)["agent"] == ""


def test_the_presets_are_settings_that_can_be_saved(ws):
    for preset in ANSWER_PRESETS:
        seen = read(ws)
        save(ws, seen, changed(seen, conversation={k: v for k, v in preset.items() if k != "id"}))
    assert all(set(p["scopes"]) <= set(SCOPES) for p in ACCESS_PRESETS)
    defaults = read(ws)["presets"]["answers"][1]
    assert ws.store.get("settings", "default")["context_default"] == defaults["context_chars"]


def test_an_external_agent_reaches_neither(ws):
    for method in ("memo.research_settings", "memo.research_settings_save", "memo.developer_delete"):
        with pytest.raises(ValueError, match="METHOD_NOT_ALLOWED"):
            ws.call(method, {})


@pytest.mark.parametrize("program", [r"C:\Program Files\Memorive\Memorive.exe", r"D:\工具 \"x'#: y\Memorive.exe", "/opt/memorive"])
def test_each_agent_reads_the_same_command(program):
    arguments = ["--memo-agent", "--workspace", r"D:\资料\a b", "--client", "client_1", "--mcp"]
    told = forms([program, *arguments])
    assert set(told) == set(AGENTS)
    codex = tomllib.loads(told["codex"]["text"])["mcp_servers"]["memorive"]
    claude = json.loads(told["claude-code"]["text"])["mcpServers"]["memorive"]
    (row,), = (entry["insert"] for entry in yaml.safe_load(told["deepseek-harness"]["text"]))
    antigravity = json.loads(told["antigravity"]["text"])["mcpServers"]["memorive"]
    assert row["name"] == "@deepseek-ai/dsh-mcp-client" and (row["config"]["serverName"], row["config"]["transport"]) == ("memorive", "stdio")
    for server in (codex, claude, row["config"], antigravity):
        assert (server["command"], server["args"]) == (program, arguments)


def test_the_configuration_of_a_client_has_the_forms(ws):
    made = ws.developer.save(CLIENT)
    value = ws.call("memo.developer_config", {"client_id": made["id"]}, desktop=True)
    server = value["mcp"]["mcpServers"]["memorive"]
    assert json.loads(value["forms"]["claude-code"]["text"])["mcpServers"]["memorive"] == server
    assert tomllib.loads(value["forms"]["codex"]["text"])["mcp_servers"]["memorive"] == server
