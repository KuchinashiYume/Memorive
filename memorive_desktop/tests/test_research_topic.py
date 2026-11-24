"""What of a project's earlier statements goes into a research question (research/workspace/topic.py).

A project collects what the user says in all its conversations. No material here; the model is a stand-in that keeps
the prompts it was given.
"""
from __future__ import annotations

import json

import pytest

from memorive.research.workspace.service import ResearchWorkspace

CHAT = {"profile_ref": "api:chat", "eligible": True, "profile_kind": "API", "binding_hash": "c", "model_name": "chat"}
REPLY = {"model_name": "m", "execution_receipt": {"status": "PASS", "token_usage": {"input_tokens": 3}}}


class Desk:
    def __init__(self, root):
        self.prompts = []
        self.ws = ResearchWorkspace(root, catalog=lambda: [dict(CHAT)], model=self.model)
        thread = self.ws.thread_create()
        self.ws.attachments.configure(thread["id"], thread["revision"], {"profile_ref": "api:chat"})
        self.thread, self.project, self.asked = thread["id"], thread["project"], 0

    def model(self, *, profile_ref, prompt, job_id, response_schema):
        self.prompts.append(prompt)
        return dict(REPLY, response={"missing": "a paper", "background": ""})

    def ask(self, question):
        self.asked += 1
        job = self.ws.ask(self.thread, question, f"request-{self.asked:04d}")
        for future in list(self.ws.futures.values()):
            future.result(timeout=120)
        return self.ws.job_status(job["id"])

    def said_before(self, texts):
        """The project as it is after these were said, each in its own conversation (written as commit_answer writes them)."""
        with self.ws.store.tx() as db:
            row = self.ws.topic._load(self.project, db)
            for n, text in enumerate(texts):
                thread = self.ws.store.get("thread", self.thread, db=db)
                thread.update(messages=[{"id": f"msg_{n}", "role": "user", "text": text, "parent_answer_id": None}], selected_answers={})
                thread.pop("revision")
                thread = self.ws.store.put("thread", f"thread_made_{n}", self.project, dict(thread, id=f"thread_made_{n}"), db=db)
                row["entries"] += self.ws.topic._user_entries(thread, thread["messages"])
            self.ws.topic._save(row, db)

    def sent(self):
        """(the topic of the last request, the user's statements in it)."""
        stable = json.loads(self.prompts[-1].split("<SOURCE_CONTEXT>\n", 1)[1].split("\n</SOURCE_CONTEXT>", 1)[0])
        topic = stable["research_topic"]
        return topic, [e["text"] for e in topic["entries"] if e["origin"] == "exact_user_statement"]


@pytest.fixture
def desk(tmp_path):
    made = Desk(tmp_path / "workspace")
    yield made
    made.ws.close()


def test_a_project_with_hundreds_of_earlier_statements_still_answers(desk):
    # All of them used to go into every request; from about the 120th on, no question could be answered.
    desk.said_before([f"Everyday question number {n}: how does the method behave at another temperature?" for n in range(300)]
                     + ["My reactor holds only 5 litres."] + [f"Later question number {n}: and what about the pressure then?" for n in range(100)])
    desk.ask("What held 1.5 kPa?")
    job = desk.ask("And the other sample?")
    assert (job["status"], job.get("error")) == ("COMPLETE", None)
    topic, said = desk.sent()
    assert "What held 1.5 kPa?" in said  # this conversation's own
    assert "My reactor holds only 5 litres." in said  # no question: it may still rule something out
    assert "Later question number 99: and what about the pressure then?" in said and "Everyday question number 0:" not in " ".join(said)
    assert topic["omitted_earlier_statements"] == 402 - len(said) > 300
    assert len(json.dumps(topic, ensure_ascii=False)) < 9000


def test_few_statements_are_all_listed_in_the_order_they_were_made(desk):
    desk.said_before(["I work with membranes.", "Is the first one better?", "The budget is small."])
    desk.ask("What held 0.5 kPa?")
    topic, said = desk.sent()
    assert said == ["I work with membranes.", "Is the first one better?", "The budget is small."]
    assert topic["omitted_earlier_statements"] == 0


def test_a_withdrawn_statement_stays_out(desk):
    desk.said_before(["I work with membranes.", "The budget is small."])
    row = desk.ws.topic.get(desk.project)
    desk.ws.topic.change(desk.project, row["revision"], row["entries"][0]["id"], "reject")
    desk.ask("What held 0.5 kPa?")
    assert desk.sent()[1] == ["The budget is small."]


def test_the_statements_of_an_archived_conversation_stay_out(desk):
    desk.said_before(["I work with membranes.", "The budget is small."])
    thread = desk.ws.store.get("thread", "thread_made_0")
    desk.ws.store.put("thread", "thread_made_0", desk.project, dict(thread, archived=True), expected=thread["revision"])
    desk.ask("What held 0.5 kPa?")
    assert desk.sent()[1] == ["The budget is small."]
