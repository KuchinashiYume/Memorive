"""A transient artifact lookup failure must release the file lock for the next item."""
import sqlite3
import threading
from test_workspace_vision_and_handoffs import ws, _thread


def test_worker_releases_lock_and_finishes_remaining_items(ws, tmp_path, monkeypatch):
    path = tmp_path / "notes.txt"
    path.write_text("Synthetic local notes.", encoding="utf-8")
    thread = _thread(ws)
    main = threading.current_thread()
    fail = threading.Event()
    get = ws.store.get
    def read(kind, *args, **kwargs):
        if kind == "artifact" and threading.current_thread() is not main and not fail.is_set():
            fail.set()
            raise sqlite3.OperationalError("synthetic read interruption")
        return get(kind, *args, **kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(ws.store, "get", read)
        job = ws.attachments.attach(thread["id"], [str(path), str(path)])
        assert ws.futures[job["id"]].exception(timeout=15) is None
    result = ws.attachments.status(job["id"])
    first, second = result["items"]
    assert fail.is_set() and result["status"] == "PARTIAL"
    assert first["id"] == second["id"]
    assert (first["status"], first["error"], second["status"]) == ("ERROR", "synthetic read interruption", "READY")
    lock = ws.attachments._locks[first["id"]]
    assert lock.acquire(blocking=False)
    lock.release()
    assert get("artifact", first["id"])["state"] == "active"
    assert not ws.test_vision.calls
