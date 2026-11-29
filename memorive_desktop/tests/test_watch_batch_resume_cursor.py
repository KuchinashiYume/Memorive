"""A service watch cursor points to the last event a slow reader received."""
from copy import deepcopy
from types import SimpleNamespace

import pytest

from memorive.desktop.service.adapters import FacadeAdapter, RealFacadeAdapter
from memorive.desktop.service.facade import ApplicationFacade


class EventStore:
    def __init__(self, sequences):
        self.rows = [{"sequence": seq, "payload": {"value": seq}} for seq in sequences]

    def read_job(self, job_id):
        assert job_id == "job-example"
        return {}

    def read_events(self, *, job_id, after_sequence):
        return [row for row in self.rows if row["sequence"] > after_sequence]


@pytest.mark.parametrize("batch_size", [1, 2, 5, 6])
def test_resume_cursor_reads_all_remaining_events_exactly_once(batch_size):
    sequences = [2, 5, 9, 12, 16]
    store = EventStore(sequences)
    original = deepcopy(store.rows)
    adapter = RealFacadeAdapter(ApplicationFacade(store), watch_batch_max=batch_size)
    seen = []
    cursor = 0
    while len(seen) < len(sequences):
        page = adapter.call("watch_job_events", {"job_id": "job-example", "after_sequence": cursor})
        pending = [seq for seq in sequences if seq > cursor]
        visible = pending[:batch_size]
        assert [row["sequence"] for row in page["events"]] == visible
        assert page["backpressure"] == {
            "schema_version": "WatchBackpressure-v1",
            "available_count": len(pending),
            "returned_count": len(visible),
            "truncated": len(pending) > batch_size,
            "resume_after_sequence": visible[-1],
        }
        cursor = page["backpressure"]["resume_after_sequence"]
        assert page["next_sequence"] == cursor
        seen.extend(visible)
        page["events"][0]["payload"]["value"] = None
    assert seen == sequences and store.rows == original
    empty = adapter.call("watch_job_events", {"job_id": "job-example", "after_sequence": cursor})
    assert empty["events"] == [] and empty["backpressure"]["resume_after_sequence"] == cursor


def test_empty_legacy_facade_without_a_next_sequence():
    facade = SimpleNamespace(watch_job_events=lambda after_sequence: {"events": []})
    adapter = FacadeAdapter(facade, allowed_methods=("watch_job_events",), watch_batch_max=3)
    page = adapter.call("watch_job_events", {"after_sequence": 17})
    assert "next_sequence" not in page
    assert page["events"] == [] and page["backpressure"]["resume_after_sequence"] == 17
