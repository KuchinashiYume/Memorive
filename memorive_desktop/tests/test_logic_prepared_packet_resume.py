"""Resume a prepared global pass with and without a durable response from that request."""
import json
from hashlib import sha256

import pytest

from memorive.documents.data_review.logic import global_segment, segments
from tests.test_literature_review_flow import _reply, _setup


class Runner:
    def __init__(self):
        self.inputs = []

    def execute_structured_chat(self, *, prompt, **kwargs):
        self.inputs.append(prompt)
        segment = json.loads(prompt.split("\nLITERATURE_INPUT_JSON\n")[1])["segment"]
        return answer(segment)


def answer(part):
    return _reply({"completed": True, "scope_summary": "Compared the source passages.",
                   "limitations": [], "findings": [], "global_relations": {
                       "complete": True, "covered_segment_ids": part["source_segment_ids"], "checks": []}})


@pytest.mark.parametrize("saved_reply", [False, True])
def test_prepared_global_material_is_refreshed_only_before_a_new_request(tmp_path, saved_reply):
    text = "---\narchive_label: Synthetic archive row\n---\nFirst body observation.\n" + "\n".join(
        sha256(str(i).encode()).hexdigest() for i in range(12))
    runner = Runner()
    service, context, source, _ = _setup(tmp_path, text, runner)
    service.prepare_raw(context, source)
    service.data(context, enabled=False)
    parts = segments(text, max_chars=300)
    replies = []
    for p in parts:
        items = []
        if p["start_line"] <= 4 <= p["end_line"]:
            items.append({"role": "RESULT", "citation": {"line": 4, "quote": "First body observation."},
                          "summary": "First reported observation"})
        replies.append({"completed": True, "scope_summary": "Local pass", "limitations": [], "findings": [],
                        "relation_inventory": {"complete": True, "limitations": [], "items": items}})
    old = global_segment(text, parts, replies, max_chars=9000, packed_max_chars=-1)
    raw = text.splitlines()
    old["text"] = "\n".join(f"L{i}: {raw[i-1]}" for i in old["allowed_lines"])
    assert "Synthetic archive row" in old["text"]
    service.store.update(context.job_id, "GLOBAL_SOURCE_PACKET_PREPARED",
                         {"logic_state": "QUEUED", "segments": [*parts, old], "responses": replies,
                          "receipts": [_reply(r)["execution_receipt"] for r in replies]})
    if saved_reply:
        target = context.run_root / "logic_responses" / "1-global-relations-0.json"
        target.parent.mkdir()
        target.write_text(json.dumps(answer(old)), encoding="utf8")
    assert service.claim() == context.job_id
    state = service.run_claimed(context.job_id)
    assert state["logic_state"] == "COMPLETED_LIMITED", state
    stored = service.store.get(context.job_id)["segments"][-1]
    if saved_reply:
        assert runner.inputs == [] and stored == old
    else:
        assert len(runner.inputs) == 1
        assert "First body observation." in runner.inputs[0] and "Synthetic archive row" not in runner.inputs[0]
        assert json.loads(runner.inputs[0].split("\nLITERATURE_INPUT_JSON\n")[1])["segment"] == stored
