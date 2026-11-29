"""Two window actions on one durable message must both take effect."""
from concurrent.futures import ThreadPoolExecutor
import threading

from memorive.desktop.messages.controller import MessageController
from memorive.desktop.messages.product_controller import _SEED_ROWS, _event
from memorive.desktop.messages.projection import MessageProjectionEngine
from memorive.desktop.messages.store import MessageStore


def test_two_star_toggles_on_the_same_message_cancel_each_other(tmp_path, monkeypatch):
    first = MessageStore(tmp_path)
    second = MessageStore(tmp_path)
    receipt = MessageProjectionEngine(first, synthetic_only=True).ingest([_event(1, _SEED_ROWS[0])])
    assert receipt["message_created_count"] == 1
    message, = first.records()
    assert message.starred is False
    ready = threading.Barrier(2)
    first_done = threading.Event()
    first_update, second_update = first.update_record, second.update_record

    def a(*args, **kwargs):
        ready.wait(timeout=8)
        try:
            return first_update(*args, **kwargs)
        finally:
            first_done.set()

    def b(*args, **kwargs):
        ready.wait(timeout=8)
        assert first_done.wait(timeout=8)
        return second_update(*args, **kwargs)

    monkeypatch.setattr(first, "update_record", a)
    monkeypatch.setattr(second, "update_record", b)
    with ThreadPoolExecutor(max_workers=2) as pool:
        one = pool.submit(MessageController(first).toggle_star, message.message_id)
        two = pool.submit(MessageController(second).toggle_star, message.message_id)
        added, removed = one.result(timeout=12), two.result(timeout=12)
    assert added.starred and added.starred_at is not None
    assert removed.starred is False and removed.starred_at is None
    restored = MessageStore(tmp_path).get(message.message_id)
    assert restored.starred is False and restored.starred_at is None
    assert restored.read_state == message.read_state
    assert restored.collection_state == message.collection_state
