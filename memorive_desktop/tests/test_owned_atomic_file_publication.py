import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from memorive.platform import json_files
from memorive.platform.jobs import sandbox_store
from memorive.platform.ledger import writer_lock

@pytest.mark.parametrize("kind",["json","job","lease"])
@pytest.mark.parametrize("fault",["collision","replace_and_cleanup"])
def test_owned_file_and_primary_error_survive_secondary_failure(tmp_path,monkeypatch,kind,fault):
    token="d"*32
    monkeypatch.setattr(json_files.uuid,"uuid4",lambda:SimpleNamespace(hex=token))
    payload={"data":["test",3]}
    if kind=="json":
        tmp=tmp_path/f".{token}.tmp"
        dest=tmp_path/"test.json"
        write=lambda:json_files.write_json_atomic(dest,payload)
    elif kind=="job":
        store=sandbox_store.SandboxJobStore(tmp_path,owner_id="test")
        dest=store.state_path
        tmp=tmp_path/f".job_state.{os.getpid()}.{token}.tmp"
        write=lambda:store._write_state(payload)
    else:
        dest=tmp_path/writer_lock.LEASE_FILENAME
        tmp=tmp_path/f".{writer_lock.LEASE_FILENAME}.{os.getpid()}.{token}.tmp"
        lease=Mock()
        lease.as_dict.return_value=payload
        write=lambda:writer_lock.atomic_write_lease(tmp_path,lease)
    dest.write_bytes(b"previous")
    if fault=="collision":
        tmp.write_bytes(b"another writer")
        with pytest.raises(FileExistsError):write()
        assert tmp.read_bytes()==b"another writer"
    else:
        primary=PermissionError("synthetic replace")
        secondary=OSError("synthetic unlink")
        def denied_replace(*args):raise primary
        original=Path.unlink
        def denied_unlink(path,*args,**kwargs):
            if path==tmp:raise secondary
            return original(path,*args,**kwargs)
        monkeypatch.setattr(json_files.os,"replace",denied_replace)
        monkeypatch.setattr(Path,"unlink",denied_unlink)
        with pytest.raises(PermissionError) as caught:write()
        assert caught.value is primary
        assert tmp.is_file()
    assert dest.read_bytes()==b"previous"
