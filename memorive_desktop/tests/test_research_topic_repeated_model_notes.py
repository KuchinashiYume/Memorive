from copy import deepcopy

import pytest

from tests.test_answer_followups import answered, ask, example


@pytest.mark.parametrize("mode", ["repeat", "distinct", "old_repeat", "old_conflict"])
def test_repeated_response_notes_leave_the_project_readable(answered, mode):
    ws, tid, aid, fake = answered
    project = ws.thread_get(tid)["project"]

    def with_notes(**request):
        result = fake(**request)
        if "answer" in result["response"]:
            note = {"kind": "hypothesis", "quote": "Growth at 37 C", "evidence_ids": []}
            other = dict(note, kind="open_question") if mode == "distinct" else deepcopy(note)
            result["response"]["research_notes"] = [note, other] if mode in {"repeat", "distinct"} else [note]
        return result

    ws.model = with_notes
    job = ask(ws, tid, example.QUESTION, "notes-0002", aid)
    assert job["status"] == "COMPLETE" and len(fake.calls) == 2
    if mode.startswith("old_"):
        row = ws.store.get("research_topic", project)
        source = next(e for e in row["entries"] if e["origin"] == "model_candidate")
        duplicate = deepcopy(source)
        if mode == "old_conflict":
            duplicate["text"] = "Different historical content."
        row["entries"].append(duplicate)
        ws.store.put("research_topic", project, project, row, expected=row["revision"])
    if mode == "old_conflict":
        with pytest.raises(ValueError, match="TOPIC_STATE_INVALID"):
            ws.topic.get(project)
        return
    visible = [e for e in ws.topic.get(project)["entries"] if e["origin"] == "model_candidate"]
    assert [e["kind"] for e in visible] == (["hypothesis", "open_question"] if mode == "distinct" else ["hypothesis"])
    assert all(e["anchor"]["message_id"] == job["answer_id"] for e in visible)
    assert ask(ws, tid, example.QUESTION, "notes-0003", aid)["status"] == "COMPLETE"
