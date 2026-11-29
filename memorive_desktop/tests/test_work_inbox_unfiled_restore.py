"""A newly restored note can only be cleared after a durable filing for its bytes."""
import os
from pathlib import Path
from memorive.research.workspace import work_memory
from test_work_memory_files import CODEX, WorkMemory, _inbox_with_a_note, data_root, ws


def test_restored_notes_survive_when_the_transaction_did_not_archive_them(ws, data_root, monkeypatch):
    made, folder, inbox = _inbox_with_a_note(ws, data_root)
    path = folder / "inbox.md"
    earlier = path.read_bytes()
    incoming = folder / "editor-backup"
    incoming.write_bytes(earlier)
    path.write_bytes(b"New local editing state")
    after = work_memory.state_after_commit
    def restore(*args):
        result = after(*args)
        os.replace(incoming, path)
        return result
    work = WorkMemory(ws)
    args = dict(work_id=made["work"]["work_id"], records=[{"kind":"progress","text":"Collected notes."}],
                inbox_filed=inbox["sha256"])
    with monkeypatch.context() as patch:
        patch.setattr(work_memory, "state_after_commit", restore)
        result = work.update("default", CODEX, **args)
    assert result["inbox_emptied"] is False
    assert path.read_bytes() == earlier and ws.store.get("work_inbox", inbox["sha256"]) is None
    assert len(result["records"]) == 1 and not incoming.exists()
    retried = work.update("default", CODEX, **args)
    assert retried["inbox_emptied"] is True
    assert ws.store.get("work_inbox", inbox["sha256"])["notes"] == inbox["notes"]
