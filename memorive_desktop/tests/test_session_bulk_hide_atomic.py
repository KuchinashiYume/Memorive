"""A batch hidden through the session manager has one durable outcome, including retries."""
import json
from pathlib import Path

import pytest

from memorive.sessions.controller import SessionProductError, SessionsProductController


def controller(tmp_path):
    roots={"codex_home":tmp_path/"first","claude_home":tmp_path/"second"}
    return SessionsProductController(object(),object(),tmp_path/"contracts",tmp_path/"fixtures",
                                    tmp_path/"state",source_roots=roots)


def seed(ctrl):
    state=ctrl._load()
    state["sessions"]={key:{"local_projection_id":key,"provider_id":"codex","deleted":False}
                       for key in ("alpha","beta","gamma")}
    ctrl._save(state)


@pytest.mark.parametrize("unavailable",["missing","hidden","deleted"])
def test_unavailable_member_keeps_every_previous_row(tmp_path, unavailable):
    ctrl=controller(tmp_path)
    seed(ctrl)
    state=ctrl._load()
    key="beta"
    if unavailable=="missing": key="unknown"
    elif unavailable=="hidden":state["hidden_projection_ids"]=["beta"]
    else:state["sessions"]["beta"]["deleted"]=True
    ctrl._save(state)
    previous=ctrl.state_path.read_bytes()
    with pytest.raises(SessionProductError,match="^SESSION_NOT_FOUND$"):
        ctrl.call("sessions.bulk_delete_local",{"local_projection_ids":["alpha",key]})
    assert ctrl.state_path.read_bytes()==previous


def test_interrupted_batch_has_no_partial_prefix_and_can_retry(tmp_path, monkeypatch):
    ctrl=controller(tmp_path)
    seed(ctrl)
    previous=ctrl.state_path.read_bytes()
    original=Path.replace
    def fail_complete_write(path,target):
        if target==ctrl.state_path:
            candidate=json.loads(path.read_text(encoding="utf8"))
            if "gamma" in candidate["hidden_projection_ids"]:
                raise OSError("synthetic disk failure")
        return original(path,target)
    ids=["beta","alpha","gamma"]
    with monkeypatch.context() as patch:
        patch.setattr(Path,"replace",fail_complete_write)
        with pytest.raises(OSError,match="synthetic disk failure"):
            ctrl.call("sessions.bulk_delete_local",{"local_projection_ids":ids})
    assert ctrl.state_path.read_bytes()==previous
    assert not list(ctrl.state_root.glob("*.next"))
    receipt=ctrl.call("sessions.bulk_delete_local",{"local_projection_ids":ids})
    assert receipt["success_count"]==3 and receipt["blocked_count"]==0
    assert receipt["remote_session_mutations"]==0
    assert [r["local_projection_id"] for r in receipt["receipts"]]==ids
    assert all(r["local_projection_hidden"] and not r["source_record_deleted"] for r in receipt["receipts"])
    state=ctrl._load()
    assert state["hidden_projection_ids"]==sorted(ids) and set(state["sessions"])==set(ids)


@pytest.mark.parametrize("bad", [[], ["alpha","alpha"], [None], [""]])
def test_invalid_batch_remains_a_validation_error(tmp_path,bad):
    ctrl=controller(tmp_path)
    seed(ctrl)
    old=ctrl.state_path.read_bytes()
    with pytest.raises(SessionProductError,match="^SESSION_IDS_INVALID$"):
        ctrl.call("sessions.bulk_delete_local",{"local_projection_ids":bad})
    assert ctrl.state_path.read_bytes()==old


def test_single_hide_contract_and_retry(tmp_path):
    ctrl=controller(tmp_path)
    seed(ctrl)
    for missing in ("","unknown"):
        with pytest.raises(SessionProductError,match="^SESSION_NOT_FOUND$"):
            ctrl.call("sessions.delete_local",{"local_projection_id":missing})
    assert ctrl.call("sessions.delete_local",{"local_projection_id":"alpha"}) == {
        "schema_version":"SessionsDeleteReceipt-v2","local_projection_id":"alpha",
        "local_projection_hidden":True,"local_projection_deleted":False,
        "source_record_deleted":False,"remote_session_mutated":False,"status":"PASS",
    }
    with pytest.raises(SessionProductError,match="^SESSION_NOT_FOUND$"):
        ctrl.call("sessions.delete_local",{"local_projection_id":"alpha"})
