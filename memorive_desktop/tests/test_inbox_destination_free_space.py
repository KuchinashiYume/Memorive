"""A synthetic import must compare bytes against the volume where its retained copy will live."""
from pathlib import Path
from types import SimpleNamespace
import shutil
import pytest

from memorive.documents.inbox.controller import InboxController
from memorive.documents.inbox.contracts import InboxError
from memorive.documents.inbox.path_policy import PathSecurityPolicy


@pytest.mark.parametrize("free,expected", [(106, "QUEUED"), (105, "ERROR"), (0, "ERROR")])
def test_copy_is_gated_by_destination_headroom(tmp_path, monkeypatch, free, expected):
    data, source = tmp_path / "data", tmp_path / "source"
    source.mkdir()
    incoming = source / "paper.txt"
    incoming.write_bytes(b"123456")
    box = InboxController(data_root=data, source_roots=[source], minimum_free_bytes=100,
                          include_sample_projection=False)
    calls = []
    def space(path):
        calls.append(Path(path).resolve())
        return SimpleNamespace(free=free)
    monkeypatch.setattr(shutil, "disk_usage", space)
    result = box.import_paths([incoming],request_id="disk-bound")
    row = result["items"][0]["item"]
    assert row["state"] == expected
    assert len(calls) == 1 and calls[0].samefile(box.bound_root)
    if expected == "ERROR":
        assert row["error"]["code"] == "IMPORT_DISK_SPACE_INSUFFICIENT"
        assert row["error"]["retryable"] and list(box.bound_root.iterdir()) == []
    assert incoming.read_bytes() == b"123456"


def test_uncreated_destination_can_be_preflighted_and_override_stays_offline(tmp_path, monkeypatch):
    src = tmp_path / "source.txt"
    src.write_bytes(b"ok")
    calls = []
    def space(path):
        if not Path(path).is_dir():
            raise FileNotFoundError(str(path))
        calls.append(Path(path).resolve())
        return SimpleNamespace(free=1234567)
    monkeypatch.setattr(shutil, "disk_usage", space)
    dst = tmp_path / "new" / "deeper"
    assert PathSecurityPolicy([tmp_path],dst).inspect(src)["free_bytes"] == 1234567
    assert len(calls) == 1 and calls[0].samefile(tmp_path) and not dst.exists()
    assert PathSecurityPolicy([tmp_path],dst,probe_overrides={src:{"free_bytes":2000000}}).inspect(src)["free_bytes"] == 2000000
    assert len(calls) == 1

def test_unreadable_destination_reports_a_retryable_failure_before_copy(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    incoming = source / "paper.txt"
    incoming.write_bytes(b"123")
    box = InboxController(data_root=tmp_path / "data",source_roots=[source],include_sample_projection=False)
    def deny(path):
        raise PermissionError("synthetic volume unavailable")
    monkeypatch.setattr(shutil, "disk_usage", deny)
    item = box.import_paths([incoming],request_id="disk-unavailable")["items"][0]["item"]
    assert item["state"] == "ERROR" and item["error"]["code"] == "IMPORT_DESTINATION_UNAVAILABLE"
    assert item["error"]["retryable"] and list(box.bound_root.iterdir()) == []
