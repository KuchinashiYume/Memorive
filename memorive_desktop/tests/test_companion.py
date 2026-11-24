"""What the companion in a connected app may call (research/workspace/companion.py): small answers, its own connection only,
and no temporary conversation. No model: questions are answered by a stand-in.
"""
from __future__ import annotations

import io
import json
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

from memorive.models.gateway.research_prompt_cache import decode_research_prompt
from memorive.research.workspace.service import ResearchWorkspace

CHAT = {"profile_ref": "api:chat", "eligible": True, "profile_kind": "API", "binding_hash": "c", "model_name": "chat"}
RECEIPT = {"model_name": "m", "execution_receipt": {"status": "PASS", "token_usage": {"input_tokens": 3}}}


class Desk:
    def __init__(self, root):
        self.ws = ResearchWorkspace(root / "workspace", catalog=lambda: [dict(CHAT)], model=self.model)
        self.vault = root / "vault"
        self.vault.mkdir()
        (self.vault / "k12.md").write_text("# Growth of K12\n\n" + "Growth doubled at 37 C in every flask.\n" * 60, encoding="utf-8")
        self.connection = self.ws.connections.save("default", "Notes", "obsidian", str(self.vault), writeback=True)
        preview = self.ws.connections.preview(self.connection["id"], paths=["k12.md"])
        self.ws.connections.commit(preview["id"], preview["preview_hash"])
        self.asked = 0

    def model(self, *, profile_ref, prompt, job_id, response_schema):
        if "words" in response_schema.get("properties", {}):
            return dict(RECEIPT, response={"words": ["growth", "flask"]})
        ids = [e["id"] for e in decode_research_prompt(prompt)["evidence"]]
        return dict(RECEIPT, response={"answer": "It doubled [1].", "citations": ids[:1], "needs_agent": False})

    def call(self, method, **params):
        return self.ws.connections.companion("connector." + method, {"connection_id": self.connection["id"], **params})

    def conversation(self, question="What doubled?", **more):
        self.asked += 1
        thread = self.ws.thread_create(**more)
        self.ws.attachments.configure(thread["id"], thread["revision"], {"profile_ref": "api:chat", "include_project": True})
        self.ws.ask(thread["id"], question, f"request-{self.asked:04d}")
        for future in list(self.ws.futures.values()):
            future.result(timeout=60)
        return thread["id"]


@pytest.fixture
def desk(tmp_path):
    made = Desk(tmp_path)
    yield made
    made.ws.close()


def test_a_panel_is_filled_by_one_small_answer(desk):
    thread = desk.conversation()
    for n in range(12):
        desk.conversation(f"What doubled in flask {n}?")
    found = desk.call("view", thread_id=thread)
    assert found["connection"]["project_name"] == "默认研究项目" and found["desktop_online"] is False
    [document] = found["documents"]["items"]
    assert (document["title"], document["state"]) == ("k12", "active") and "abstract" not in document
    assert len(found["threads"]["items"]) == 13 and found["thread"]["items"]["title"]
    question, answer = found["thread"]["items"]["messages"]
    assert (question["role"], answer["text"], answer["citations"][0]["title"]) == ("user", "It doubled [1].", "k12")
    # A list of conversations used to hold the whole of them: 8 MB from the fortieth on, which no plugin takes.
    assert len(json.dumps(found)) < 20000 < len(json.dumps(desk.ws.store.list("thread", "default")))


def test_what_the_plugin_has_is_not_sent_again(desk):
    thread = desk.conversation()
    first = desk.call("view", thread_id=thread)
    have = {part: first[part]["stamp"] for part in ("documents", "tasks", "threads", "thread")}
    again = desk.call("view", thread_id=thread, have=have)
    assert all(again[part] == {"stamp": have[part]} for part in have)
    desk.conversation("Another one?")
    changed = desk.call("view", thread_id=thread, have=have)
    assert "items" in changed["threads"] and "items" not in changed["thread"]
    only = desk.call("view", parts=["tasks"])
    assert set(only) == {"connection", "desktop_online", "tasks"}


def test_the_answer_to_a_question_is_followed(desk):
    action = desk.call("queue", kind="ask", question="What doubled?", request_id="r1")
    [waiting] = desk.call("view", parts=["tasks"])["tasks"]["items"]["actions"]
    assert (waiting["status"], waiting["answer"], waiting["question"]) == ("QUEUED", None, "What doubled?")
    desk.ws.connections.pump()
    for future in list(desk.ws.futures.values()):
        future.result(timeout=60)
    found = desk.call("view", parts=["tasks"])
    [done] = found["tasks"]["items"]["actions"]
    assert found["desktop_online"] is True and (done["id"], done["status"], done["answer"]) == (action["id"], "DISPATCHED", "COMPLETE")
    assert desk.call("view", parts=["thread"], thread_id=done["thread_id"])["thread"]["items"]["busy"] is False


def test_a_temporary_conversation_stays_in_the_window(desk):
    thread = desk.ws.thread_create(title="private", temporary=True)["id"]
    assert thread not in [t["id"] for t in desk.call("chat")["threads"]] + [t["id"] for t in desk.call("view")["threads"]["items"]]
    for method, params in (("chat", {}), ("view", {}), ("handoff", {"question": "x"}), ("queue", {"kind": "ask", "question": "x"}),
                           ("queue", {"kind": "agent", "question": "x"})):
        with pytest.raises(ValueError, match="THREAD_NOT_FOUND"):
            desk.call(method, thread_id=thread, **params)
    action = desk.call("queue", kind="ask", question="x", request_id="r1")  # queued by an earlier version for such a conversation
    desk.ws.store.put("connector_action", action["id"], "default", dict(desk.ws.store.get("connector_action", action["id"]), thread_id=thread))
    desk.ws.connections.pump()
    assert desk.ws.store.get("connector_action", action["id"])["error"] == "THREAD_NOT_FOUND"


def test_a_conversation_of_another_project_is_refused(desk):
    other = desk.ws.project_save("Other")["id"]
    thread = desk.ws.thread_create(project=other)["id"]
    for method, params in (("chat", {}), ("queue", {"kind": "ask", "question": "x"})):
        with pytest.raises(ValueError, match="PROJECT_SCOPE_MISMATCH"):
            desk.call(method, thread_id=thread, **params)


def test_connections_of_all_projects_are_listed_with_their_names(desk, tmp_path):
    other = desk.ws.project_save("Membranes")["id"]
    folder = tmp_path / "other"
    folder.mkdir()
    desk.ws.connections.save(other, "Library", "zotero", str(folder))
    listed = desk.ws.connections.companion("connector.connections", {})["connections"]
    assert {(c["name"], c["project_name"]) for c in listed} == {("Notes", "默认研究项目"), ("Library", "Membranes")}
    assert [c["name"] for c in desk.ws.connections.companion("connector.connections", {"project": other})["connections"]] == ["Library"]


def test_calls_are_answered_line_by_line_by_one_process(desk, tmp_path):
    source = Path(__file__).resolve().parents[1] / "source"
    started = time.monotonic()
    process = subprocess.Popen([sys.executable, "-X", "utf8", str(source / "memorive/research/workspace/agent_entry.py"), "--workspace",
                                str(desk.ws.store.root), "--connector-serve"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               text=True, encoding="utf-8", env=dict(os.environ, PYTHONUTF8="1"))

    def ask(number, method, **params):
        process.stdin.write(json.dumps({"id": number, "method": "connector." + method, "params": dict(params, connection_id=desk.connection["id"])}) + "\n")
        process.stdin.flush()
        return json.loads(process.stdout.readline())

    try:
        first = ask(1, "view")
        begun = time.monotonic() - started
        assert first["id"] == 1 and first["result"]["documents"]["items"][0]["title"] == "k12"
        assert ask(2, "chat", thread_id="chat_other") == {"id": 2, "error": "THREAD_NOT_FOUND"}
        asked = time.monotonic()
        for number in range(3, 13):
            assert ask(number, "search", query="growth", limit=2)["result"]["results"]
        assert time.monotonic() - asked < 10 * begun  # only the first has to start the program
        process.stdin.write("not json\n")
        process.stdin.flush()
        assert json.loads(process.stdout.readline()) == {"id": None, "error": "TOOL_ARGUMENTS_INVALID"}
    finally:
        process.stdin.close()
        assert process.wait(20) == 0  # it ends with the app


def test_a_call_that_fails_does_not_end_the_process(desk, monkeypatch):
    from memorive.research.workspace import companion
    from memorive.research.workspace.agent_entry import error_code

    def broken(*_, **__):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(companion, "documents", broken)
    said = io.StringIO()
    lines = io.StringIO("".join(json.dumps({"id": n, "method": "connector." + m, "params": dict(p, connection_id=desk.connection["id"])}) + "\n"
                                for n, (m, p) in enumerate([("view", {}), ("search", {"query": "growth"})])))
    companion.serve(desk.ws.connections, lines, said, error_code)
    first, second = map(json.loads, said.getvalue().splitlines())
    assert first == {"id": 0, "error": "MEMO_IO_ERROR"} and second["result"]["results"]


def test_it_ends_when_nothing_is_asked(desk):
    from memorive.research.workspace import companion

    class Silent:
        def readline(self, most):
            time.sleep(30)

    started = time.monotonic()
    companion.serve(desk.ws.connections, Silent(), io.StringIO(), str, idle=.3)
    assert time.monotonic() - started < 10


def test_version_1_of_the_plugins_is_still_answered(desk):
    thread = desk.conversation()
    state, chat = desk.call("state"), desk.call("chat", thread_id=thread)
    assert state["documents"][0]["title"] == "k12" and state["jobs"][0]["status"] == "COMPLETE" and "actions" in state
    assert [m["role"] for m in chat["messages"]] == ["user", "assistant"] and chat["revision"]
