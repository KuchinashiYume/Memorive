import json
from pathlib import Path
import pytest
from browser_companion_support import companion

@pytest.mark.parametrize("entry",["identity","downloads"])
def test_losing_an_enumerated_download_keeps_the_other_candidate(tmp_path,monkeypatch,entry):
    api=companion()
    folder=tmp_path/"downloads"
    folder.mkdir()
    monkeypatch.setattr(api,"_browser_session_download_roots",lambda:[folder])
    monkeypatch.setattr(api,"_browser_session_managed_root",lambda:tmp_path/"managed")
    monkeypatch.setattr(api,"_browser_companion_state_path",lambda:tmp_path/"setup.json")
    monkeypatch.setattr(api,"_retain_browser_session_artifact",lambda path,raw:path.name)
    prefix="memorive-browser-companion-identity-" if entry=="identity" else "memorive-session-library-deepseek-"
    absent=folder/(prefix+"a.json")
    survivor=folder/(prefix+"b.json")
    absent.write_text("{}","utf8")
    receipt={"schema_version":"MEMORIVE_BROWSER_COMPANION_IDENTITY_V1","extension_id":"a"*32,
             "extension_version":"1","observed_at":"2026-01-01T00:00:00Z","browser_family":"EDGE"}
    survivor.write_text(json.dumps(receipt) if entry=="identity" else "invalid synthetic JSON","utf8")
    stat=Path.stat
    is_file=Path.is_file
    armed=False
    def after_enumeration(path,*args,**kwargs):
        nonlocal armed
        found=is_file(path,*args,**kwargs)
        if path.name==absent.name and found:armed=True
        return found
    def while_ordering(path,*args,**kwargs):
        nonlocal armed
        if armed and path.name==absent.name:
            armed=False
            absent.unlink()
        return stat(path,*args,**kwargs)
    monkeypatch.setattr(Path,"is_file",after_enumeration)
    monkeypatch.setattr(Path,"stat",while_ordering)
    if entry=="identity":
        found=api._latest_browser_companion_identity_receipt(current_extension_version="1")
        assert found["path"]==survivor.name and found["extension_id"]==receipt["extension_id"]
    else:
        found=api.sync_browser_sessions_from_downloads()
        assert found["candidate_file_count"]==2 and found["failure_count"]==1
        assert found["failures"][0]["source_name"]==survivor.name
    assert not absent.exists() and survivor.is_file()
