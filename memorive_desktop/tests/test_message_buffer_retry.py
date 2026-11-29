"""A rejected or unwritten batch must leave pending events from earlier receipts intact."""
import pytest
from memorive.desktop.messages.product_controller import _event, _SEED_ROWS
from memorive.desktop.messages.projection import MessageProjectionEngine, ProjectionIntegrityError
from memorive.desktop.messages.store import MessageStore


@pytest.mark.parametrize("failure", ["overflow", "bad_tail", "write", "none"])
def test_retry_uses_last_successful_buffer(tmp_path, monkeypatch, failure):
    store = MessageStore(tmp_path)
    engine = MessageProjectionEngine(store, max_buffer=2)
    def event(n):
        return _event(n, _SEED_ROWS[3])
    assert engine.ingest([event(2)])["pending_sequences"] == [2]
    if failure == "overflow":
        with pytest.raises(ProjectionIntegrityError, match="MESSAGE_EVENT_BUFFER_OVERFLOW"):
            engine.ingest([event(3), event(4)])
    elif failure == "bad_tail":
        with pytest.raises(ProjectionIntegrityError, match="MESSAGE_EVENT_SEQUENCE_INVALID"):
            engine.ingest([event(3), dict(event(4), sequence=False)])
    elif failure == "write":
        def broken(*args):
            raise OSError("synthetic disk failure")
        with monkeypatch.context() as patch:
            patch.setattr(store, "_write", broken)
            with pytest.raises(OSError, match="synthetic disk failure"):
                engine.ingest([event(1)])
    assert store.load()["state"]["projection"]["cursor"] == 0
    retried = engine.ingest([event(1)])
    assert retried["cursor"] == 2 and retried["pending_sequences"] == []
    assert [a["sequence"] for a in retried["actions"]] == [1,2]
    assert engine.ingest([event(2)])["duplicate_count"] == 1


def test_two_waiting_batches_preserve_both_gaps(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    store = MessageStore(tmp_path)
    engine = MessageProjectionEngine(store)
    event = lambda n: _event(n, _SEED_ROWS[3])
    barrier = Barrier(2)
    transaction = store.transaction
    def committed(mutator):
        result = transaction(mutator)
        barrier.wait(timeout=10)
        return result
    with monkeypatch.context() as patch:
        patch.setattr(store, "transaction", committed)
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(engine.ingest,[event(n)]) for n in (3,4)]
            for future in futures:
                assert future.result(timeout=15)["cursor"] == 0
    contiguous = engine.ingest([event(1),event(2)])
    assert contiguous["cursor"] == 4 and contiguous["pending_sequences"] == []
