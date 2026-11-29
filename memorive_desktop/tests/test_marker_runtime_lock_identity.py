"""Marker runtime identity names the manifest actually used to verify its files."""
import hashlib
import json
import os
from pathlib import Path
import pytest
from memorive.documents.processing.document_structure import marker_runtime


@pytest.mark.parametrize("replace", [False,True])
def test_identity_comes_from_verified_lock(tmp_path, monkeypatch, replace):
    root = tmp_path / "runtime"
    python = root / "venv" / "Scripts" / "python.exe"
    python.parent.mkdir(parents=True)
    python.write_bytes(b"fixture only; never executed")
    member = root / "weights.txt"
    member.write_bytes(b"synthetic weights")
    old = {"schema":"MemoriveMarkerRuntime-v1","files":[{"path":member.name,"sha256":hashlib.sha256(member.read_bytes()).hexdigest()}]}
    lock = root/"RUNTIME_LOCK.json"
    lock.write_bytes(json.dumps(old, indent=2).replace("\n","\r\n").encode())
    expected = hashlib.sha256(lock.read_bytes()).hexdigest()
    pending = root/"incoming"
    pending.write_bytes(json.dumps(dict(old,files=[])).encode())
    real_hash = marker_runtime.file_sha
    inspected = []
    def hash_member(path):
        if Path(path) == member:
            inspected.append(path)
            if replace:
                os.replace(pending, lock)
        return real_hash(path)
    monkeypatch.setattr(marker_runtime, "file_sha", hash_member)
    result = marker_runtime.inspect_runtime(root)
    assert result["verified"] and inspected == [member]
    assert result["lock_sha256"] == expected
