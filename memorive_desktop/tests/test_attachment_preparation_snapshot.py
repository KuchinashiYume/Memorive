"""The attachment worker must prepare the bytes that the item selected."""
import os
import threading
from pathlib import Path
import pytest
from PIL import Image
from test_workspace_vision_and_handoffs import ws, _thread, _attach


@pytest.mark.parametrize("kind", ["txt", "png"])
def test_worker_rejects_replacement_before_indexing(ws, tmp_path, monkeypatch, kind):
    selected, other = tmp_path / ("chosen." + kind), tmp_path / ("other." + kind)
    if kind == "png":
        Image.new("RGB",(24,24),"red").save(selected)
        Image.new("RGB",(24,24),"blue").save(other)
    else:
        selected.write_bytes(b"Selected text.")
        other.write_bytes(b"Different synthetic text.")
    thread = _thread(ws)
    ready, resume = threading.Event(), threading.Event()
    original = ws.attachments._pages
    def pause(artifact, ref, job):
        ready.set()
        assert resume.wait(10)
        return original(artifact, ref, job)
    with monkeypatch.context() as patch:
        patch.setattr(ws.attachments, "_pages", pause)
        job = ws.attachments.attach(thread["id"], [str(selected)])
        try:
            assert ready.wait(10)
            item_id = job["items"][0]["id"]
            path = Path(ws.store.get("artifact", item_id)["path"])
            os.replace(other, path)
        finally:
            resume.set()
        ws.futures[job["id"]].result(timeout=20)
    finished = ws.attachments.status(job["id"])
    assert finished["status"] == "PARTIAL"
    assert finished["items"][0]["error"] == "ATTACHMENT_SNAPSHOT_CONFLICT"
    assert not ws.test_vision.calls
    with ws.store.read() as db:
        assert db.execute("SELECT count(*) FROM chunks WHERE artifact_id=?", (item_id,)).fetchone()[0] == 0
    path.write_bytes(selected.read_bytes())
    assert _attach(ws, thread, selected)["status"] == "COMPLETE"
    assert len(ws.test_vision.calls) == int(kind == "png")
