"""The service's exported contiguous event cursor can resume without expanding its entire history."""
import json

import pytest

from memorive.desktop.service import EventCursorReconciler


def test_cursor_public_observations_and_acknowledged_history_size(record_property):
    start = 60_000
    stream = EventCursorReconciler(after_sequence=start, max_buffer=3)
    transcript = []

    def observe(action):
        try:
            result = action()
        except (ValueError, RuntimeError) as exc:
            result = [type(exc).__name__, str(exc), getattr(exc, "code", ""), getattr(exc, "context", {})]
        transcript.append(result)

    # Include stale and repeated records, a gap, out-of-order lists, a generator, drain limits,
    # buffer overflow, malformed input after a valid item, and a retry.
    observe(lambda: stream.ingest([{"sequence": start}, {"sequence": 1}]))
    observe(lambda: stream.ingest([{"sequence": start + 3, "value": {"a": [1]}}, {"sequence": start + 1}]))
    observe(lambda: stream.drain(1))
    observe(lambda: stream.ingest(({"sequence": n} for n in [start + 2, start + 3])))
    observe(lambda: stream.ingest([{"sequence": start + 4}, {"sequence": start + 5}]))
    observe(lambda: stream.drain())
    observe(lambda: stream.ingest([{"sequence": start + 4}, {"sequence": None}]))
    observe(lambda: stream.ingest([{"sequence": start + 4}]))
    observe(lambda: stream.drain(0))
    observe(lambda: stream.drain(-1))
    observe(lambda: stream.drain())
    observe(lambda: stream.ingest([]))
    record_property("observations", json.dumps(transcript, sort_keys=True, separators=(",", ":")))
    record_property("retained_sequences", str(len(stream._seen)))
    assert stream.cursor == start + 4
    assert len(stream._seen) == 0, "a contiguous cursor already represents each acknowledged sequence"
