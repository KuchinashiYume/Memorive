"""Questions from a connected app (research/workspace/connections.py): about one paper or the whole project, the place an excerpt
opens in, and an answer as a note. The model is a stand-in; nothing is sent.
"""
from __future__ import annotations

import pytest

from memorive.models.gateway.research_prompt_cache import decode_research_prompt
from tests.test_connected_sources import Desk as Sources
from tests.test_connected_sources import pdf

CHAT = {"profile_ref": "api:chat", "eligible": True, "profile_kind": "API", "binding_hash": "c", "model_name": "chat"}
AGENT = {"profile_ref": "cli:codex", "eligible": True, "profile_kind": "CLI", "binding_hash": "a", "model_name": "gpt", "adapter_id": "codex_cli"}


class Desk(Sources):
    def __init__(self, root):
        super().__init__(root)
        self.ws.catalog = lambda: [dict(CHAT), dict(AGENT)]
        self.ws.model = self.ws.agent_model = self.model
        self.shown = []
        (self.vault / "meeting.md").write_text("# Meeting\n\nWe doubted the pressure rise of 1.8 kPa.\n", encoding="utf-8")
        pdf(self.vault / "papers" / "coated.pdf", "Fibres.", "The pressure rise was 1.8 kPa per day.")
        self.bring(self.notes, paths=["meeting.md", "papers/coated.pdf"])
        self.ids = {d["title"]: d["id"] for d in self.documents()}
        settings = self.ws.settings()
        self.ws.settings_save({"profile_ref": "api:chat"}, settings["revision"])

    def model(self, *, profile_ref, prompt, job_id, response_schema):
        receipt = {"model_name": "m", "execution_receipt": {"status": "PASS", "token_usage": {"input_tokens": 1}}}
        if "words" in response_schema.get("properties", {}):
            return dict(receipt, response={"words": ["pressure", "rise"]})
        evidence = decode_research_prompt(prompt)["evidence"]
        self.shown.append(({e["title"] for e in evidence}, prompt))
        ids = [i for _, i in sorted({e["title"]: e["id"] for e in evidence}.items())]
        answer = {"answer": "The rise was 1.8 kPa [1], which was doubted [2].", "citations": ids[:2], "needs_agent": False}
        if "opportunities" in response_schema.get("properties", {}):
            answer["opportunities"] = []
        return dict(receipt, response=answer)

    def ask(self, kind="ask", **more):
        action = self.connections.queue(self.notes["id"], kind, question="How much was the pressure rise?", **more)
        self.connections.pump()
        for future in list(self.ws.futures.values()):
            future.result(timeout=60)
        action = self.ws.store.get("connector_action", action["id"])
        assert action["status"] == "DISPATCHED", action.get("error")
        return action["result"]["thread_id"]


@pytest.fixture
def desk(tmp_path):
    made = Desk(tmp_path)
    yield made
    made.ws.close()


def test_a_question_about_one_paper_is_answered_from_it(desk):
    thread = desk.ask(source_ids=[desk.ids["meeting"]])
    assert desk.shown[-1][0] == {"meeting"}
    desk.ask(thread_id=thread, source_ids=[desk.ids["coated"]])  # the next question, about another one
    assert desk.shown[-1][0] == {"coated"}
    desk.ask()
    assert desk.shown[-1][0] == {"meeting", "coated"}


def test_an_existing_conversation_keeps_its_own_scope(desk):
    thread = desk.ask()
    before = desk.ws.thread_get(thread)
    desk.ask(thread_id=thread, source_ids=[desk.ids["meeting"]])
    after = desk.ws.thread_get(thread)
    assert desk.shown[-1][0] == {"meeting"} and all(before[k] == after[k] for k in ("artifact_ids", "include_project", "scope"))


def test_an_agent_gets_the_chosen_material_and_is_told(desk):
    thread = desk.ask()
    desk.ask("agent", thread_id=thread, source_ids=[desk.ids["meeting"]])
    titles, prompt = desk.shown[-1]
    assert titles == {"meeting"} and "meeting" in desk.ws.thread_get(thread)["messages"][-2]["text"].splitlines()[-1]


def test_what_was_changed_or_taken_out_is_not_asked(desk):
    desk.connections.remove(desk.notes["id"], [desk.ids["meeting"]])
    with pytest.raises(ValueError, match="DOCUMENT_SOURCE_CHANGED"):
        desk.connections.queue(desk.notes["id"], "ask", question="x", source_ids=[desk.ids["meeting"]])


def test_excerpts_are_found_in_one_paper_or_in_all(desk):
    both = desk.connections.search(desk.notes["id"], "pressure rise")["results"]
    assert {(r["title"], r["material"], r["mine"]) for r in both} == {("meeting", "note", True), ("coated", "document", True)}
    one = desk.connections.search(desk.notes["id"], "pressure rise", source_ids=[desk.ids["coated"]])["results"]
    assert {r["title"] for r in one} == {"coated"} and one[0]["page"] == 2


def test_an_excerpt_opens_in_its_place(desk):
    row = desk.connections.search(desk.notes["id"], "pressure rise", source_ids=[desk.ids["coated"]])["results"][0]
    found = desk.connections.open(desk.notes["id"], row["id"], row["content_hash"])
    assert (found["path"], found["page"], found["link"]) == ("papers\\coated.pdf", 2, "[[papers/coated.pdf#page=2")
    (desk.vault / "papers" / "coated.pdf").rename(desk.vault / "b.pdf")
    desk.connections.moved(desk.notes["id"], [{"from": "papers/coated.pdf", "to": "b.pdf"}])
    assert desk.connections.open(desk.notes["id"], row["id"], row["content_hash"])["path"] == "b.pdf"  # the same excerpt, in its new place
    (desk.vault / "b.pdf").unlink()
    desk.connections.refresh(desk.notes["id"])
    with pytest.raises(ValueError, match="EVIDENCE_INACTIVE"):
        desk.connections.open(desk.notes["id"], row["id"], row["content_hash"])


def test_an_answer_becomes_a_note_with_links(desk):
    thread = desk.ask()
    answer = desk.ws.thread_get(thread)["messages"][-1]
    note = desk.connections.answer(desk.notes["id"], thread, answer["id"])
    assert note["text"].startswith("# How much was the pressure rise?") and "1.8 kPa [1]" in note["text"]
    assert "1. [[papers/coated.pdf#page=" in note["text"] and "2. [[meeting.md|meeting]]" in note["text"]
    markup = desk.connections.answer(desk.library["id"], thread, answer["id"], "html")["text"]
    assert '<h1>How much' in markup and 'href="obsidian://open?vault=vault&amp;file=meeting.md"' in markup
    (desk.vault / "meeting.md").write_text("# Meeting\n\nOther words.\n", encoding="utf-8")
    desk.connections.update(desk.notes["id"], paths=["meeting.md"])
    changed = desk.connections.answer(desk.notes["id"], thread, answer["id"])["text"]
    assert "[[meeting.md" not in changed and "meeting, " in changed  # what it cited is not there any more
    with pytest.raises(ValueError, match="ANSWER_NOT_FOUND"):
        desk.connections.answer(desk.notes["id"], thread, "msg_other")
