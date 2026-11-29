"""An unbound English selection asks which sentence before dispatching a review."""
import pytest
from test_answer_followups import answered, ask, last_reply


@pytest.mark.parametrize("selection", ["This sentence", "THIS SENTENCE", "this sentence"])
def test_unspecified_sentence_does_not_review_the_whole_answer(answered, selection):
    workspace, thread, material, model = answered
    before = len(model.calls)
    job = ask(workspace, thread, f"Please review {selection} in the previous answer", "unnamed-0001", material)
    reply = last_reply(workspace, thread)
    assert (job["status"], reply.get("e1_action"), reply.get("e1_pending_request")) == ("COMPLETE", "clarify", "review")
    assert reply["citations"] == [] and len(model.calls) == before
