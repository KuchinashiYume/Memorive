"""What turns an answer away when it is saved (research/workspace/topic.py, validate_snapshot): a statement it was given that the user
took back meanwhile, or a cited source that changed. Another answer of the project and material that was read again do not. No model.
"""
from __future__ import annotations

import threading

import pytest

from tests.test_connected_questions import Desk as Questions


class Desk(Questions):
    """Questions whose model waits until it is let go."""

    def __init__(self, root):
        self.asked, self.go = threading.Semaphore(0), threading.Semaphore(0)
        super().__init__(root)

    def model(self, *, profile_ref, prompt, job_id, response_schema):
        if "words" not in response_schema.get("properties", {}):
            self.asked.release()
            assert self.go.acquire(timeout=60)
        return super().model(profile_ref=profile_ref, prompt=prompt, job_id=job_id, response_schema=response_schema)

    def begin(self, question="How much was the pressure rise?", number=1):
        thread = self.ws.thread_create()
        self.ws.attachments.configure(thread["id"], thread["revision"], {"profile_ref": "api:chat", "include_project": True})
        return thread["id"], self.ws.ask(thread["id"], question, f"request-{number:04d}")["id"]

    def end(self, *jobs):
        for future in [f for i, f in self.ws.futures.items() if i in jobs]:
            future.result(timeout=60)
        return [(j["status"], j.get("error")) for j in (self.ws.store.get("job", i) for i in jobs)]


@pytest.fixture
def desk(tmp_path):
    made = Desk(tmp_path)
    yield made
    for _ in range(8):
        made.go.release()
    made.ws.close()


def test_a_note_that_is_not_cited_is_written_on_while_the_model_answers(desk):
    (desk.vault / "other.md").write_text("# Other\n\nNothing about it.\n", encoding="utf-8")
    desk.bring(desk.notes, paths=["other.md"])
    _, job = desk.begin()
    assert desk.asked.acquire(timeout=30)
    (desk.vault / "other.md").write_text("# Other\n\nMore words.\n", encoding="utf-8")
    assert desk.connections.update(desk.notes["id"], paths=["other.md"])["items"][0]["change"] == "updated"
    desk.go.release()
    assert desk.end(job) == [("COMPLETE", None)]


def test_a_cited_note_that_changes_while_the_model_answers_turns_the_answer_away(desk):
    _, job = desk.begin()
    assert desk.asked.acquire(timeout=30)
    (desk.vault / "meeting.md").write_text("# Meeting\n\nWe did not doubt the pressure rise any more.\n", encoding="utf-8")
    desk.connections.update(desk.notes["id"], paths=["meeting.md"])
    desk.go.release()
    [(status, error)] = desk.end(job)
    assert status == "ERROR" and error.startswith("EVIDENCE_")


def test_two_questions_at_once_are_both_answered(desk):
    (one, first), (two, second) = desk.begin(number=1), desk.begin("Who doubted the pressure rise?", 2)
    desk.go.release()
    desk.go.release()
    assert desk.end(first, second) == [("COMPLETE", None)] * 2
    assert all(len(desk.ws.thread_get(t)["messages"]) == 2 for t in (one, two))


def test_a_statement_taken_back_while_the_model_answers_turns_the_answer_away(desk):
    _, before = desk.begin("Assume that the pressure rise must stay below 2 kPa.", 1)
    desk.go.release()
    assert desk.end(before) == [("COMPLETE", None)]
    [entry] = [e for e in desk.ws.topic.get("default")["entries"] if e["origin"] == "exact_user_statement"]
    desk.asked.acquire(timeout=30)
    _, job = desk.begin("How much was the pressure rise?", 2)
    assert desk.asked.acquire(timeout=30)
    desk.ws.topic.change("default", desk.ws.topic.get("default")["revision"], entry["id"], "reject")
    desk.go.release()
    assert desk.end(job) == [("ERROR", "TOPIC_CHANGED_DURING_REQUEST")]
