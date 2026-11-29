"""Stopping one conversation's attachment copy must not publish a fragment to other conversations."""
import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest

from test_attachments import attach, workspace


@pytest.fixture
def selection(workspace, tmp_path):
    first, second = workspace.thread_create(), workspace.thread_create()
    path = tmp_path / "selected.md"
    raw = b"Evidence belonging to both conversations.\n" * 4
    path.write_bytes(raw)
    snapshot = workspace.attachments.root / (hashlib.sha256(raw).hexdigest() + ".md")
    return first, second, path, raw, snapshot


def test_two_conversations_attach_the_same_complete_bytes(workspace, selection, monkeypatch):
    first, second, source, raw, target = selection
    both = Barrier(2)
    exists = Path.exists
    def observed(path):
        result = exists(path)
        if path.name == target.name and not result:
            both.wait(timeout=15)
        return result
    with monkeypatch.context() as patch:
        patch.setattr(Path, "exists", observed)
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(workspace.attachments.attach, t["id"], [str(source)]) for t in (first, second)]
            ids = [f.result(timeout=35)["id"] for f in jobs]
    for jid in ids:
        workspace.futures[jid].result(timeout=35)
    rows = [workspace.attachments.status(jid)["items"][0] for jid in ids]
    assert all(row["status"] == "READY" for row in rows), "incomplete attachment publication"
    assert len({r["id"] for r in rows}) == 1
    assert all(workspace.thread_get(t["id"])["artifact_ids"] == [rows[0]["id"]] for t in (first, second))
    artifact = workspace.store.get("artifact", rows[0]["id"])
    extracted = Path(artifact["extraction_path"])
    assert target.read_bytes() == raw
    assert set(target.parent.iterdir()) == {target, extracted}
    assert hashlib.sha256(extracted.read_bytes()).hexdigest() == artifact["extraction_hash"]
    assert raw.decode().strip() in json.loads(extracted.read_text(encoding="utf8"))[0][1]


def test_failed_partial_write_leaves_the_attachment_retryable(workspace, selection, monkeypatch):
    first, second, source, raw, target = selection
    class Broken:
        def __init__(self, stream):
            self.stream = stream
        def __enter__(self):
            return self
        def __exit__(self, *args):
            self.stream.close()
        def write(self, data):
            self.stream.write(data[:3])
            self.stream.flush()
            raise OSError("interrupted attachment write")
    opened, fdopen = Path.open, os.fdopen
    def fail_direct(path, mode="r", *a, **k):
        stream = opened(path, mode, *a, **k)
        return Broken(stream) if path.name == target.name and mode == "xb" else stream
    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", fail_direct)
        patch.setattr(os, "fdopen", lambda *a, **k: Broken(fdopen(*a, **k)))
        attempt = attach(workspace, first, source)
    assert attempt["items"][0]["error"] == "interrupted attachment write"
    assert list(target.parent.iterdir()) == [], "incomplete attachment publication"
    assert attach(workspace, second, source)["status"] == "COMPLETE"
    assert target.read_bytes() == raw


@pytest.mark.parametrize("intact", [True, False])
def test_preexisting_attachment_is_retained(workspace, selection, intact):
    thread, _, source, raw, target = selection
    target.write_bytes(raw if intact else b"recorded damage")
    result = attach(workspace, thread, source)
    if intact:
        assert result["status"] == "COMPLETE" and target.read_bytes() == raw
    else:
        assert result["items"][0]["error"] == "ATTACHMENT_SNAPSHOT_CONFLICT"
        assert target.read_bytes() == b"recorded damage"
