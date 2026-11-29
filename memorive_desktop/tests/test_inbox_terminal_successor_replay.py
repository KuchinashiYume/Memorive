import pytest

from memorive.documents.inbox import InboxController


@pytest.mark.parametrize("outcome", ["success","failure","pending","pending_projection_lost"])
def test_frozen_successor_intent_replay_preserves_current_state(tmp_path, outcome):
    incoming = tmp_path/"incoming"
    incoming.mkdir()
    source = incoming/"paper.md"
    source.write_bytes(b"synthetic test paper")
    inbox = InboxController(source_roots=[incoming], data_root=tmp_path/"state", include_sample_projection=False)
    item = inbox.import_paths([source], request_id="intake")["items"][0]["item"]
    key = item["item_id"]
    inbox.store.update_item(key, "PREDECESSOR_FINISHED", lambda row: row.update(state="HANDED_OFF",job_id="previous"))
    args = dict(predecessor_job_id="previous", successor_job_id="successor", resume_from_node_id="analysis",
                idempotency_key="frozen-successor")
    first = inbox.dispatch_core_successor(key, **args)
    if outcome in {"success","failure"}:
        success = outcome == "success"
        inbox.record_dispatch_receipt("frozen-successor", succeeded=success, terminal=True,
            reason_code="NONE" if success else "TEST_FAILURE", production_ingestion_performed=True,
            job_id="successor", terminal_receipt={"job_id":"successor","terminal_state":"SUCCEEDED" if success else "FAILED",
                                                  "receipt_sha256":"A"*64})
    elif outcome == "pending_projection_lost":
        inbox.store.update_item(key, "RESTORE_PREVIOUS_STATE", lambda row: row.update(state="HANDED_OFF",job_id="previous"))
    before = inbox.store.read_item(key)
    before_events = inbox.store.events()
    again = inbox.dispatch_core_successor(key, **args)
    after = inbox.store.read_item(key)
    assert again["replayed"] and first["intent"]["intent_id"] == again["intent"]["intent_id"]
    if outcome == "pending_projection_lost":
        assert after["state"] == "PROCESSING" and after["job_id"] == "successor"
    else:
        assert after == before, "completed successor was placed back in the execution queue"
        assert inbox.store.events() == before_events
    assert source.read_bytes() == b"synthetic test paper"
