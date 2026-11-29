import hashlib
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from types import SimpleNamespace

import pytest
from memorive.research.workspace import evidence


@pytest.fixture
def library(tmp_path):
    raw = b"frozen library paper\n" * 30
    digest = hashlib.sha256(raw).hexdigest()
    index = evidence.EvidenceIndex(SimpleNamespace(root=tmp_path))
    dest = index.files.snapshot(digest, ".md")
    return index, raw, digest, dest


def test_two_importers_publish_one_complete_snapshot(library, monkeypatch):
    index, raw, digest, dest = library
    other = evidence.EvidenceIndex(SimpleNamespace(root=index.files.workspace))
    both = Barrier(2)
    exists = Path.exists
    def snapshot_exists(path):
        result = exists(path)
        if path.name == dest.name and not result:
            both.wait(timeout=10)
        return result
    with monkeypatch.context() as patch:
        patch.setattr(Path, "exists", snapshot_exists)
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(owner._snapshot, raw, digest, ".md") for owner in (index, other)]
            outcomes = [type(job.exception()).__name__ if job.exception() else job.result() for job in jobs]
    assert outcomes == [dest, dest], "snapshot publication incomplete"
    assert list(dest.parent.iterdir()) == [dest]
    assert dest.read_bytes() == raw


def test_interrupted_snapshot_write_can_be_retried(library, monkeypatch):
    index, raw, digest, dest = library
    class Broken:
        def __init__(self, f):
            self.f = f
        def __enter__(self):
            return self
        def __exit__(self, *args):
            self.f.close()
        def write(self, value):
            self.f.write(value[:5])
            self.f.flush()
            raise OSError("synthetic write interrupted")
    open_path, fdopen = Path.open, os.fdopen
    with monkeypatch.context() as patch:
        def path_open(path, mode="r", *args, **kwargs):
            f = open_path(path, mode, *args, **kwargs)
            return Broken(f) if mode == "xb" else f
        patch.setattr(Path, "open", path_open)
        patch.setattr(os, "fdopen", lambda fd, mode, *a, **k: Broken(fdopen(fd, mode, *a, **k)))
        with pytest.raises(OSError, match="synthetic write interrupted"):
            index._snapshot(raw, digest, ".md")
    assert list(dest.parent.iterdir()) == [], "snapshot publication incomplete"
    assert index._snapshot(raw, digest, ".md").read_bytes() == raw


@pytest.mark.parametrize("intact", [True, False])
def test_existing_snapshot_is_verified_without_overwrite(library, intact):
    index, raw, digest, dest = library
    dest.parent.mkdir()
    content = raw if intact else b"old incomplete copy"
    dest.write_bytes(content)
    if intact:
        assert index._snapshot(raw, digest, ".md") == dest
    else:
        with pytest.raises(ValueError, match="LIBRARY_SOURCE_HASH_MISMATCH"):
            index._snapshot(raw, digest, ".md")
    assert dest.read_bytes() == content
