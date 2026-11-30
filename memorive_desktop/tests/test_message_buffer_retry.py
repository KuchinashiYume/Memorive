"""A rejected or unwritten batch must leave pending events from earlier receipts intact."""
import os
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
        failures = {n: repr(future.exception()) for n, future in zip((3, 4), futures)
                    if future.exception() is not None}
        assert not failures, failures
        assert [future.result()["cursor"] for future in futures] == [0, 0]
    contiguous = engine.ingest([event(1),event(2)])
    assert contiguous["cursor"] == 4 and contiguous["pending_sequences"] == []


@pytest.mark.skipif(os.name != "nt", reason="Windows byte-range locking")
def test_first_projection_waits_for_the_locked_byte(tmp_path, monkeypatch):
    import msvcrt
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from memorive.desktop.messages.projection_lock import projection_lock

    attempted_or_done = Event()
    entered = Event()
    locking = msvcrt.locking

    def observe(fd, mode, length):
        try:
            return locking(fd, mode, length)
        except OSError:
            if mode == msvcrt.LK_NBLCK:
                attempted_or_done.set()
            raise

    def acquire():
        with projection_lock(tmp_path):
            entered.set()

    lock_path = tmp_path / "message_projection_store.lock"
    with lock_path.open("x+b", buffering=0) as holder, ThreadPoolExecutor(max_workers=1) as pool:
        # Windows permits locking byte zero of an empty file.
        locking(holder.fileno(), msvcrt.LK_NBLCK, 1)
        try:
            monkeypatch.setattr(msvcrt, "locking", observe)
            future = pool.submit(acquire)
            future.add_done_callback(lambda _: attempted_or_done.set())
            assert attempted_or_done.wait(timeout=10)
            if future.done():
                future.result()
            assert not entered.is_set()
        finally:
            locking(holder.fileno(), msvcrt.LK_UNLCK, 1)
        future.result(timeout=10)
    assert entered.is_set()
    assert lock_path.read_bytes() == b"0"
