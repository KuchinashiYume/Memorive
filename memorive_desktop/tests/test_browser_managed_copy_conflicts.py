"""A caller may only receive a managed path containing the bytes it submitted."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
from pathlib import Path
import threading

import pytest

from browser_companion_support import companion


def test_two_imports_racing_for_one_filename_preserve_both_snapshots(tmp_path, monkeypatch):
    api = companion()
    api.profile_root = tmp_path / "profile"
    target = tmp_path / "same.json"
    managed = api._browser_session_managed_root()
    contents = [b'{"capture":1}', b'{"capture":2}']
    ready = threading.Barrier(2)
    first_finished = threading.Event()
    write = Path.write_bytes
    def pause_after_staging(file, data):
        result = write(file, data)
        if file.name.startswith(".session."):
            ready.wait(timeout=7)
            if data == contents[1]:
                assert first_finished.wait(7)
        return result
    monkeypatch.setattr(Path, "write_bytes", pause_after_staging)
    with ThreadPoolExecutor(max_workers=2) as workers:
        futures = [workers.submit(api._retain_browser_session_artifact, target, value) for value in contents]
        try:
            first = futures[0].result(timeout=10)
        finally:
            first_finished.set()
        paths = [first, futures[1].result(timeout=10)]
    assert len(set(paths)) == 2
    assert [p.read_bytes() for p in paths] == contents
    assert all(p.parent == managed for p in paths) and not list(managed.glob("*.tmp"))


def test_conflict_at_hash_suffix_leaves_existing_files_and_reports_failure(tmp_path):
    api = companion()
    api.profile_root = tmp_path / "profile"
    managed = api._browser_session_managed_root()
    managed.mkdir(parents=True)
    source = tmp_path / "same.json"
    content = b"wanted"
    expected = managed / ("same-" + hashlib.sha256(content).hexdigest()[:12] + ".json")
    (managed / "same.json").write_bytes(b"previous")
    expected.write_bytes(b"locally edited earlier copy")
    with pytest.raises(FileExistsError):
        api._retain_browser_session_artifact(source, content)
    assert (managed / "same.json").read_bytes() == b"previous"
    assert expected.read_bytes() == b"locally edited earlier copy"
    assert set(managed.iterdir()) == {expected, managed / "same.json"}
