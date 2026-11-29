"""A filed note and its identity come from the same read of the editable inbox."""
from pathlib import Path
import os
from test_work_memory_files import CODEX, WorkMemory, _inbox_with_a_note, data_root, ws


def test_saved_inbox_text_matches_the_filed_bytes(ws, data_root, monkeypatch):
    made, folder, inbox = _inbox_with_a_note(ws, data_root)
    path = folder / "inbox.md"
    incoming = folder / "editor.tmp"
    incoming.write_bytes(b"Other notes made by the editor\n")
    original_read = Path.read_bytes
    captures = []
    def read_and_edit(active):
        raw = original_read(active)
        if active == path and not captures:
            captures.append(raw)
            os.replace(incoming, path)
        return raw
    with monkeypatch.context() as edit:
        edit.setattr(Path, "read_bytes", read_and_edit)
        receipt = WorkMemory(ws).update("default", CODEX, work_id=made["work"]["work_id"],
                    records=[{"kind":"progress","text":"Filed initial notes."}], inbox_filed=inbox["sha256"])
    assert len(captures) == 1
    assert receipt["inbox_emptied"] is False
    assert path.read_bytes() == b"Other notes made by the editor\n"
    saved = ws.store.get("work_inbox", inbox["sha256"])
    assert saved["notes"] == inbox["notes"]
    assert saved["records"] == receipt["records"]
