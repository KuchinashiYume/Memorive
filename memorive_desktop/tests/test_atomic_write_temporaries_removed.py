"""A file replaced whole leaves no temporary file next to it when the write fails: the settings files, model
execution records and exam score history (platform/json_files.py, write_json_atomic), the sandbox job
store's state (platform/jobs/sandbox_store.py) and the writer lock's lease (platform/ledger/writer_lock.py)."""
from pathlib import Path

import pytest

from memorive.platform import json_files
from memorive.platform.jobs import sandbox_store
from memorive.platform.ledger import writer_lock


def _temporaries(folder):
    return sorted(path.name for path in folder.iterdir() if path.name.endswith(".tmp"))


def test_a_failure_just_before_the_move_leaves_the_old_file_and_no_temporary(tmp_path):
    target = tmp_path / "settings.json"
    json_files.write_json_atomic(target, {"a": 1})
    before = target.read_bytes()

    def fail(stage, temporary):
        raise OSError("SYNTHETIC_WRITE_FAILURE")

    with pytest.raises(OSError, match="SYNTHETIC_WRITE_FAILURE"):
        json_files.write_json_atomic(target, {"a": 2}, before_replace=fail)
    assert target.read_bytes() == before
    assert _temporaries(tmp_path) == []


def test_a_move_that_fails_leaves_no_temporary(tmp_path):
    target = tmp_path / "taken.json"
    target.mkdir()  # a folder where the file goes: the move fails
    with pytest.raises(OSError):
        json_files.write_json_atomic(target, {"a": 1})
    assert target.is_dir()
    assert _temporaries(tmp_path) == []


def test_a_write_that_goes_through_leaves_only_the_file(tmp_path):
    target = tmp_path / "settings.json"
    json_files.write_json_atomic(target, {"b": [1, "二"]})
    assert target.read_bytes() == json_files.canonical_json_bytes({"b": [1, "二"]}) + b"\n"
    assert sorted(path.name for path in tmp_path.iterdir()) == ["settings.json"]


def _failing_replace(monkeypatch, module, prefix):
    """os.replace fails for the temporary files whose name starts with prefix; other moves go through."""
    real = module.os.replace

    def replace(source, target):
        if Path(source).name.startswith(prefix):
            raise OSError("SYNTHETIC_REPLACE_FAILURE")
        return real(source, target)

    monkeypatch.setattr(module.os, "replace", replace)


def test_a_job_state_that_cannot_be_moved_into_place_leaves_no_temporary(tmp_path, monkeypatch):
    store = sandbox_store.SandboxJobStore(tmp_path, owner_id="test")
    store.create_job({"job_id": "J1", "version": 1, "control_state": "QUEUED"})
    before = store.state_path.read_bytes()
    _failing_replace(monkeypatch, sandbox_store, ".job_state.")
    with pytest.raises(OSError, match="SYNTHETIC_REPLACE_FAILURE"):
        store.create_job({"job_id": "J2", "version": 1, "control_state": "QUEUED"})
    assert store.state_path.read_bytes() == before
    assert _temporaries(tmp_path) == []


def test_a_lease_that_cannot_be_moved_into_place_leaves_no_temporary(tmp_path, monkeypatch):
    _failing_replace(monkeypatch, writer_lock, "." + writer_lock.LEASE_FILENAME + ".")
    with pytest.raises(OSError, match="SYNTHETIC_REPLACE_FAILURE"):
        with writer_lock.KernelWriterLock(tmp_path, owner_id="test"):
            pass
    assert writer_lock.read_lease_bytes(tmp_path) is None
    assert _temporaries(tmp_path) == []
