"""What a local client with a limited grant gets (research/workspace/developer_api.py, developer_protocol.py). Models and services are
stand-ins; nothing is sent.
"""
from __future__ import annotations

import json

import pytest

from memorive.research.workspace.developer_api import SCHEMAS, SCOPES
from memorive.research.workspace.developer_protocol import ScopedProtocol
from tests.test_connected_questions import Desk, Services


@pytest.fixture
def desk(tmp_path):
    made = Desk(tmp_path)
    yield made
    made.ws.close()


def client(desk, *scopes):
    return desk.ws.developer.save({"name": "Agent", "enabled": True, "projects": ["default"], "connection_ids": [], "scopes": list(scopes)})["id"]


def test_a_search_without_a_grant_of_models_asks_no_service(desk):
    services = Services(desk, "LOCAL")
    found = desk.ws.developer.call(client(desk, "read"), "memo.search", {"query": "pressure rise", "project": "default"})["results"]
    assert {r["title"] for r in found} == {"meeting", "coated"} and services.asked == []
    desk.ws.developer.call(client(desk, "read", "model"), "memo.search", {"query": "pressure rise", "project": "default"})
    assert set(services.asked) == {"doi", "vectors", "ranking"}


class Agent:
    """The interface as an agent has it: JSON-RPC messages."""

    def __init__(self, desk, client_id):
        self.protocol, self.number = ScopedProtocol(desk.ws, client_id), 0
        self.ask("initialize")
        self.protocol.handle({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def ask(self, method, **params):
        self.number += 1
        return self.protocol.handle({"jsonrpc": "2.0", "id": self.number, "method": method, "params": params})

    def tools(self):
        return {t["name"]: t for t in self.ask("tools/list")["result"]["tools"]}

    def call(self, tool, **arguments):
        answer = self.ask("tools/call", name=tool, arguments=arguments)["result"]
        return answer["isError"], answer["content"][0]["text"]


def test_every_tool_says_what_it_is_for(desk):
    tools = Agent(desk, client(desk, *SCOPES)).tools()
    assert {m.replace(".", "_") for m in SCHEMAS} == set(tools) and all(len(t["description"].split()) > 3 for t in tools.values())
    assert "content_hash" in tools["memo_read_evidence"]["description"] and tools["memo_search"]["annotations"]["openWorldHint"]
    assert not Agent(desk, client(desk, "read")).tools()["memo_search"]["annotations"]["openWorldHint"]


def test_a_found_excerpt_is_read_with_its_hash(desk):
    agent = Agent(desk, client(desk, "read"))
    row = json.loads(agent.call("memo_search", query="pressure rise", project="default")[1])["results"][0]
    failed, text = agent.call("memo_read_evidence", evidence_id=row["id"], project="default", expected_hash=row["content_hash"])
    assert not failed and json.loads(text)["text"] == row["text"]
    assert agent.call("memo_read_evidence", evidence_id=row["id"], project="default", expected_hash="0" * 64) == (True, "EVIDENCE_VERSION_CONFLICT")


def test_a_client_that_is_switched_off_can_only_be_told_so(desk):
    identity = client(desk, "read")
    agent, saved = Agent(desk, identity), desk.ws.store.get("developer_client", identity)
    desk.ws.developer.save({k: saved[k] for k in ("name", "projects", "connection_ids", "scopes")} | {"enabled": False}, identity, saved["revision"])
    assert set(agent.tools()) == {"memo_capabilities"} and "switched off" in agent.tools()["memo_capabilities"]["description"]
    for tool, arguments in (("memo_capabilities", {}), ("memo_projects", {}), ("memo_search", {"query": "pressure rise", "project": "default"})):
        failed, text = agent.call(tool, **arguments)
        assert failed and text.startswith("CLIENT_DISABLED_OR_UNKNOWN: ")
