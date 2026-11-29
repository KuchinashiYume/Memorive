import pytest

from memorive.research.recommendations.feedback_store import FeedbackStore


@pytest.mark.parametrize("action", ["NO_CLICK", "TIMEOUT", "NO_DECISION", "ALREADY_READ", "UNKNOWN"])
def test_feedback_store_handles_the_taxonomys_ignored_actions(tmp_path, action):
    store = FeedbackStore(tmp_path)
    item = dict(candidate_id="c", work_cluster_id="w", primary_direction_id="d", direction_revision=1,
                manifestation_id="m", position=1, channel="CORE", evidence_refs=["example"])
    exposure = store.expose("run", "A" * 64, item, "shown")
    original = store.path.read_bytes()
    if action == "UNKNOWN":
        with pytest.raises(ValueError, match="DECISION_TYPE_UNSUPPORTED"):
            store.decide(exposure["event_id"], action, "decision")
    elif action == "ALREADY_READ":
        event = store.decide(exposure["event_id"], action, "decision")
        assert event["decision_type"] == action and store.eligibility(item)["eligibility"] == "INELIGIBLE"
        return
    else:
        try:
            for _ in range(2):
                assert store.decide(exposure["event_id"], action, "ignored") is None
        except TypeError:
            pytest.fail("ignored event reached the ledger")
    assert store.path.read_bytes() == original and len(store.snapshot()["events"]) == 1
