"""Two clients that file the same inbox return the same committed work record."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import threading
from memorive.research.workspace import work_memory
from test_work_memory_files import CODEX, WorkMemory, _inbox_with_a_note, data_root, ws


def test_clients_share_the_first_committed_filing(ws, data_root, monkeypatch):
    made, folder, inbox = _inbox_with_a_note(ws, data_root)
    original_tx = ws.store.tx
    after_commit = threading.Barrier(2)
    state = threading.local()
    @contextmanager
    def coordinated_tx():
        first = not getattr(state, "entered", False)
        state.entered = True
        with original_tx() as db:
            yield db
        if first:
            after_commit.wait(timeout=10)
    def file_note():
        return WorkMemory(ws).update("default", CODEX, work_id=made["work"]["work_id"],
                 records=[{"kind":"progress","text":"Filed one shared inbox."}], inbox_filed=inbox["sha256"])
    with monkeypatch.context() as patch:
        patch.setattr(ws.store, "tx", coordinated_tx)
        patch.setattr(work_memory, "empty_inbox", lambda *_: False)
        with ThreadPoolExecutor(max_workers=2) as pool:
            replies = [pool.submit(file_note) for _ in range(2)]
            first, second = [f.result(timeout=25) for f in replies]
    assert first["records"] == second["records"]
    rows = [r for r in ws.store.list("work_record","default") if r["text"] == "Filed one shared inbox."]
    assert [r["id"] for r in rows] == [first["records"][0]["record_id"]]
    assert ws.store.get("work_inbox",inbox["sha256"])["records"] == first["records"]
    assert sum(bool(r.get("inbox_filed_before")) for r in [first,second]) == 1
