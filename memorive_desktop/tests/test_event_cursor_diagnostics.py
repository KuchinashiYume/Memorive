"""Event cursor receipts distinguish repeated rows, input order, and unresolved gaps."""
import pytest

from memorive.desktop.service import EventCursorReconciler
from memorive.desktop.service.errors import BackpressureExceeded, ProtocolViolation


@pytest.mark.parametrize("make", [list, tuple, iter], ids=["list", "tuple", "iterator"])
@pytest.mark.parametrize(("sequences", "duplicates", "unordered"), [
    ([1, 1, 2], 1, False), ([3, 2, 1], 0, True), ([1, 2], 0, False)
])
def test_out_of_order_means_decreasing_sequence(make, sequences, duplicates, unordered):
    reconciler = EventCursorReconciler()
    result = reconciler.ingest(make({"sequence": s} for s in sequences))
    assert result["out_of_order_input"] is unordered
    assert result["duplicate_count"] == duplicates
    assert result["cursor"] == max(sequences)
    assert [r["sequence"] for r in reconciler.drain()] == sorted(set(sequences))


def test_gap_survives_empty_or_duplicate_pages_until_closed():
    reconciler = EventCursorReconciler()
    for batch, gap, cursor, count in [([1, 3], True, 1, 0), ([], True, 1, 0),
                                     ([3], True, 1, 1), ([2], False, 3, 0), ([1], False, 3, 1)]:
        result = reconciler.ingest([{"sequence": s} for s in batch])
        assert (result["gap_detected"], result["cursor"], result["duplicate_count"],
                result["out_of_order_input"]) == (gap, cursor, count, False)
        reconciler.drain()


def test_bad_or_overfull_page_commits_no_partial_events():
    reconciler = EventCursorReconciler(max_buffer=1)
    payload = {"sequence": 2, "data": ["first"]}
    reconciler.ingest([payload])
    payload["data"].clear()
    with pytest.raises(ProtocolViolation):
        reconciler.ingest([{"sequence": 1}, {}])
    with pytest.raises(BackpressureExceeded):
        reconciler.ingest([{"sequence": 1}])
    assert reconciler.cursor == 0 and reconciler.drain() == [{"sequence": 2, "data": ["first"]}]
    assert reconciler.ingest([{"sequence": 1}])["cursor"] == 2
