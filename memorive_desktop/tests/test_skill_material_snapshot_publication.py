"""The research skill retains original and extracted bytes before selecting the material in a conversation."""
import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest

from test_attachments import workspace


@pytest.fixture
def material(tmp_path):
    folder = tmp_path / "prepared"
    folder.mkdir()
    source = b"Synthetic original.\n"
    raw = b"Synthetic extracted text.\n"
    specs = {}
    for role, name, data in (("original","source.txt",source), ("raw","source.md",raw)):
        (folder / name).write_bytes(data)
        specs[role] = {"path":name, "sha256":hashlib.sha256(data).hexdigest()}
    payload = {"schema":"memo-source/1", **specs, "source_sha256":specs["original"]["sha256"],
               "converter":{"name":"offline"}, "warnings":[], "pages":[{"page":None,"line_start":1,"line_end":1}]}
    manifest = folder / "bundle.json"
    manifest.write_text(json.dumps(payload), encoding="utf-8")
    return manifest, source, raw


def test_two_conversations_import_the_same_bundle(workspace, material, monkeypatch):
    manifest, source, raw = material
    threads = [workspace.thread_create() for _ in range(2)]
    barrier = Barrier(2)
    exists = Path.exists
    def both_at_original(path):
        present = exists(path)
        if path.name == "original.txt" and not present:
            barrier.wait(timeout=15)
        return present
    with monkeypatch.context() as patch:
        patch.setattr(Path, "exists", both_at_original)
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(workspace.skill.import_source,t["id"],manifest) for t in threads]
            rows = [f.result() if not f.exception() else type(f.exception()).__name__ for f in futures]
    assert all(isinstance(r,dict) for r in rows), "incomplete skill snapshot publication"
    assert {r["reused"] for r in rows} == {True,False} and rows[0]["id"] == rows[1]["id"]
    assert all(workspace.thread_get(t["id"])["artifact_ids"] == [rows[0]["id"]] for t in threads)
    snapshot = workspace.store.get("artifact", rows[0]["id"])
    assert Path(snapshot["source_original_path"]).read_bytes() == source and Path(snapshot["path"]).read_bytes() == raw


def test_retry_bundle_after_partial_original_write(workspace, material, monkeypatch):
    manifest, source, raw = material
    thread = workspace.thread_create()
    class Interrupted:
        def __init__(self, stream):
            self.stream = stream
        def __enter__(self):
            return self
        def __exit__(self, *args):
            self.stream.close()
        def write(self, data):
            self.stream.write(data[:3])
            raise OSError("interrupted material write")
    opened, fdopen = Path.open, os.fdopen
    def fail_original(path, mode="r", *a, **k):
        stream = opened(path, mode, *a, **k)
        return Interrupted(stream) if mode=="xb" and path.name=="original.txt" else stream
    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", fail_original)
        patch.setattr(os, "fdopen", lambda *a, **k: Interrupted(fdopen(*a, **k)))
        with pytest.raises(OSError, match="interrupted material write"):
            workspace.skill.import_source(thread["id"],manifest)
    assert not [p for p in (workspace.store.root/"skill_sources").rglob("*") if p.is_file()], "incomplete skill snapshot publication"
    assert not workspace.thread_get(thread["id"]).get("artifact_ids")
    result = workspace.skill.import_source(thread["id"],manifest)
    assert result["status"] == "READY" and result["evidence"][0]["text"].strip() == raw.decode().strip()


@pytest.mark.parametrize("corrupt", [False,True])
def test_skill_checks_existing_original(workspace, material, corrupt):
    manifest, source, raw = material
    thread = workspace.thread_create()
    first = workspace.skill.import_source(thread["id"],manifest)
    row = workspace.store.get("artifact",first["id"])
    path = Path(row["source_original_path"])
    if corrupt:
        path.write_bytes(b"mismatch")
        with pytest.raises(ValueError,match="^SKILL_SNAPSHOT_CONFLICT$"):
            workspace.skill.import_source(thread["id"],manifest)
        assert path.read_bytes() == b"mismatch"
    else:
        second = workspace.skill.import_source(thread["id"],manifest)
        assert second["reused"] and second["evidence"] == first["evidence"] and path.read_bytes() == source
