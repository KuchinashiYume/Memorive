"""Rejected reconnect pages must leave a retry at its original cursor and timeline."""
import pytest

from memorive.desktop.current_task.events import EventIntegrityError, TimelineReconciler, WatchRecoveryController


def row(sequence, state="RUNNING", kind="NODE_PROGRESS"):
    return {"sequence": sequence, "job_id": "job_b", "attempt_id": "attempt_001",
            "control_state": state, "event_type": kind}


@pytest.mark.parametrize("failure", ["CROSS_ATTEMPT_EVENT", "SAME_SEQUENCE_CONFLICT", "TERMINAL_STATE_ROLLBACK"])
def test_rejected_page_can_be_replaced_by_the_complete_correct_page(failure):
    first = row(12)
    reconciler = TimelineReconciler("job_b", "attempt_001")
    reconciler.ingest([first])
    watch = WatchRecoveryController(reconciler)
    watch.disconnect("TEST_DISCONNECT")
    watch.begin_reconnect()
    next_page = [row(18), row(24, "SUCCEEDED", "JOB_SUCCEEDED")]
    if failure == "CROSS_ATTEMPT_EVENT":
        bad_page = [next_page[0], dict(next_page[1], attempt_id="elsewhere")]
    elif failure == "SAME_SEQUENCE_CONFLICT":
        bad_page = [next_page[0], dict(next_page[0], event_type="different")]
    else:
        bad_page = [next_page[0], next_page[1], row(29)]
    with pytest.raises(EventIntegrityError, match=failure):
        watch.reconnect(bad_page)
    assert (reconciler.cursor, reconciler.timeline(), watch.connection_state) == (12, [first], "RECONNECTING")
    accepted = watch.reconnect(next_page)["reconciliation"]
    assert accepted["events"] == next_page
    assert (accepted["accepted_count"], accepted["duplicate_count"], accepted["terminal_state"]) == (2, 0, "SUCCEEDED")
    assert reconciler.timeline() == [first, *next_page]
