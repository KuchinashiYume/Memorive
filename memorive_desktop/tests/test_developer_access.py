"""What a local client with a limited grant gets (research/workspace/developer_api.py, developer_protocol.py). Models and services are
stand-ins; nothing is sent.
"""
from __future__ import annotations

import json
from urllib.parse import parse_qsl, urlsplit

import pytest

from memorive.research.workspace.agent_protocol import validate_arguments
from memorive.research.workspace.developer_api import SCHEMAS, SCOPES, WHERE_GRANTED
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
    from memorive.research.workspace.evidence_links import PORT_FILE
    (desk.ws.store.root / PORT_FILE).write_text('54321', encoding='ascii')
    agent = Agent(desk, client(desk, "read"))
    row = json.loads(agent.call("memo_search", query="pressure rise", project="default")[1])["results"][0]
    failed, text = agent.call("memo_read_evidence", evidence_id=row["id"], project="default", expected_hash=row["content_hash"])
    read = json.loads(text)
    assert not failed and read["text"] == row["text"]
    url = urlsplit(read["desktop_url"])
    assert (url.scheme, url.netloc, url.path) == ("http", "127.0.0.1:54321", "/evidence")
    assert dict(parse_qsl(url.query)) == read["open"]["arguments"]
    assert agent.call("memo_read_evidence", evidence_id=row["id"], project="default", expected_hash="0" * 64) == (True, "EVIDENCE_VERSION_CONFLICT")


DRAFT = {"title": "t", "claim": "c", "scope": "s", "limitations": "l"}


def test_a_client_draft_names_the_registered_client_and_rejects_self_reported_proposer(desk):
    identity = client(desk, "read", "draft")
    agent = Agent(desk, identity)
    excerpt = json.loads(agent.call("memo_search", query="pressure rise", project="default")[1])["results"][0]
    arguments = dict(DRAFT, project="default", evidence_ids=[excerpt["id"]])
    assert agent.call("memo_submit_draft", **arguments, proposer={"as": "user"}) == (True, "API_ARGUMENTS_INVALID")
    for reason in ("", 42, "x" * 4001):
        assert agent.call("memo_submit_draft", **arguments, reason=reason) == (True, "API_ARGUMENTS_INVALID")
    assert desk.ws.store.list("feedback", "default") == []

    failed, text = agent.call("memo_submit_draft", **arguments, reason="  Compare the two readings.  ")
    assert not failed
    row = json.loads(text)
    assert row["reason"] == "Compare the two readings."
    assert row["proposer"] == {"as": "agent", "client_id": identity, "name": "Agent"}
    forbidden = {
        "memo_feedback_review": {"proposal_hash": row["proposal_hash"], "decision": "accept", "confirmed": True},
        "memo_feedback_retract": {"confirmed": True},
        "memo_feedback_revise": {"changes": {"claim": "Changed"}},
    }
    for tool, fields in forbidden.items():
        assert tool not in agent.tools()
        failed, message = agent.call(tool, identity=row["id"], expected_revision=row["revision"], **fields)
        assert failed and message.startswith("API_METHOD_NOT_FOUND")
    assert desk.ws.store.get("feedback", row["id"]) == row


def test_the_public_propose_alias_takes_a_reason_without_a_claimed_identity(desk):
    with desk.ws.store.read() as db:
        evidence = db.execute("SELECT id FROM chunks WHERE project=? ORDER BY id", ("default",)).fetchone()["id"]
    method = "memo.propose_feedback"
    arguments = dict(DRAFT, project="default", evidence_ids=[evidence], reason="  Another reading.  ")
    with pytest.raises(ValueError, match="^TOOL_ARGUMENTS_INVALID$"):
        validate_arguments(method, dict(arguments, proposer={"as": "user"}))
    with pytest.raises(ValueError, match="^TOOL_ARGUMENT_INVALID$"):
        validate_arguments(method, dict(arguments, reason="x" * 4001))
    row = desk.ws.call(method, validate_arguments(method, arguments))
    assert row["reason"] == "Another reading." and row["proposer"] == {"as": "agent"}


def test_material_of_a_temporary_conversation_is_not_given_out(desk, tmp_path):
    ws, secret = desk.ws, tmp_path / "secret.md"
    thread = ws.thread_create(temporary=True)
    secret.write_text("# Draft\n\n" + "The zanzibar clause of the unpublished contract says forty percent. " * 5, "utf-8")
    ws.attachments.attach(thread["id"], [str(secret)])
    for future in list(ws.futures.values()):
        future.result(timeout=60)
    material = next(a for a in ws.store.list("artifact") if a.get("temporary_thread"))
    identity = client(desk, "read", "events", "work", "draft")
    call = lambda method, **p: ws.developer.call(identity, method, p)
    assert material["id"] not in {e["id"] for e in call("memo.events")["events"]}
    with ws.store.tx() as db:  # as earlier versions wrote it
        ws.store.event("MEMO_PUBLIC_ARTIFACT", material["id"], {"project": "default", "kind": "artifact", "state": "active"}, db)
    told = call("memo.events")
    assert material["id"] not in {e["id"] for e in told["events"]} and not call("memo.events", cursor=told["next_cursor"])["events"]
    search = dict(query="zanzibar clause", project="default")
    assert call("memo.search", **search)["results"] == call("memo.search", **search, artifact_ids=[material["id"]])["results"] == []
    # The window reads it as before.
    excerpt = ws.call("memo.search", dict(search, artifact_ids=[material["id"]]), desktop=True)["results"][0]
    assert "zanzibar" in ws.call("memo.read_evidence", {"evidence_id": excerpt["id"], "project": "default"}, desktop=True)["text"]
    other = call("memo.search", query="pressure rise", project="default")["results"][0]["id"]
    for method, p in (("memo.read_evidence", {"evidence_id": excerpt["id"]}), ("memo.prepare_tension", {"evidence_ids": [excerpt["id"], other]}),
                      ("memo.work_update", {"name": "x", "records": [{"kind": "progress", "text": "x", "evidence_ids": [excerpt["id"]]}]}),
                      ("memo.submit_draft", dict(DRAFT, evidence_ids=[other, excerpt["id"]]))):
        with pytest.raises(ValueError, match="EVIDENCE_NOT_FOUND"):
            call(method, project="default", **p)
    assert call("memo.read_evidence", evidence_id=other, project="default")["text"]
    assert call("memo.submit_draft", project="default", **DRAFT, evidence_ids=[other])["state"] == "review_pending"
    # The companion of a connected app is given none of it either; its drafts are refused like the others, the window's are not.
    link = ws.connections.save("default", "Notes", "obsidian", str(secret.parent), writeback=True)
    companion = lambda method, **p: ws.connections.companion("connector." + method, {"connection_id": link["id"], **p})
    for method, p in (("read", {"evidence_id": excerpt["id"]}), ("open", {"evidence_id": excerpt["id"]}), ("draft", dict(DRAFT, evidence_ids=[excerpt["id"]]))):
        with pytest.raises(ValueError, match="EVIDENCE_NOT_FOUND"):
            companion(method, **p)
    assert companion("read", evidence_id=other)["text"] and companion("open", evidence_id=other)["text"]
    returned = companion("draft", **dict(DRAFT, title="Another"), evidence_ids=[other], reason="  More context.  ")
    assert returned["state"] == "review_pending"
    assert returned["proposer"] == {"as": "agent", "name": "Notes"} and returned["reason"] == "More context."
    # A draft with a hand-off is left to the hand-off, which looks at its sources itself.
    with pytest.raises(ValueError, match="HANDOFF_NOT_FOUND"):
        companion("draft", **DRAFT, evidence_ids=[excerpt["id"]], handoff_id="none", handoff_hash="none", request_id="request-01")
    assert ws.feedback.propose(project="default", **DRAFT, evidence_ids=[excerpt["id"]])["state"] == "review_pending"


def test_a_client_that_is_switched_off_can_only_be_told_so(desk):
    identity = client(desk, "read")
    agent, saved = Agent(desk, identity), desk.ws.store.get("developer_client", identity)
    desk.ws.developer.save({k: saved[k] for k in ("name", "projects", "connection_ids", "scopes")} | {"enabled": False}, identity, saved["revision"])
    told = agent.tools()["memo_capabilities"]["description"]
    assert set(agent.tools()) == {"memo_capabilities"} and "switched off" in told and told.endswith(f"in {WHERE_GRANTED}.")
    for tool, arguments in (("memo_capabilities", {}), ("memo_projects", {}), ("memo_search", {"query": "pressure rise", "project": "default"})):
        failed, text = agent.call(tool, **arguments)
        assert failed and text.startswith("CLIENT_DISABLED_OR_UNKNOWN: ") and text.endswith(f"in {WHERE_GRANTED}.")
