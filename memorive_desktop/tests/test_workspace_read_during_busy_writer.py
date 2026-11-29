import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from tests.test_answer_followups import answered, last_reply


@pytest.mark.parametrize("reader", ["topic", "evidence"])
@pytest.mark.parametrize("busy", [True, False])
def test_read_uses_the_committed_wal_snapshot_while_another_writer_is_busy(answered, reader, busy):
    ws, tid, aid, _fake = answered
    thread = ws.store.get("thread", tid)
    citation = last_reply(ws, tid)["citations"][0]
    def observe():
        if reader == "topic":
            return ws.topic.snapshot(thread, [aid])
        return ws.index.read(citation["id"], thread["project"], expected_hash=citation["content_hash"])
    before = observe()
    entered = threading.Event()
    release = threading.Event()

    def write():
        with ws.store.tx() as db:
            db.execute("UPDATE objects SET revision=revision+1 WHERE kind='artifact' AND id=?", (aid,))
            entered.set()
            assert release.wait(45)

    with ThreadPoolExecutor(max_workers=1) as pool:
        active = pool.submit(write) if busy else None
        try:
            if busy:
                assert entered.wait(8)
            result = observe()
            assert result == before
        finally:
            release.set()
            if active:
                active.result(timeout=8)
