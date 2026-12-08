"""Follow one completed document through the ledger, work log and messages."""

from fixture_processing import read_json


def activity(api, work, catalog, anchors):
    messages = api.call("messages.list", {})["rows"]
    completed = {row["target_locator"] for row in messages if row["severity"] == "GREEN"}
    paper = next(p for p in catalog["papers"] if "memorive://job/" + p["job"] in completed)
    job = paper["job"]
    message = next(row for row in messages if row["target_locator"] == "memorive://job/" + job and row["severity"] == "GREEN")
    request = {"message_id": message["message_id"]}
    starred = api.call("messages.toggle_star", request)
    assert starred["starred"] != message["starred"]
    api.call("messages.open_detail", request)
    accepted = api.call("messages.confirm", dict(request, from_detail=True))
    assert accepted["confirmation_state"] == "CONFIRMED_PENDING_HISTORY"
    assert api.call("messages.archive_confirmed", request)["archived_count"] == 1
    saved = next(row for row in api.call("messages.list", {"mode": "HISTORY"})["rows"] if row["message_id"] == request["message_id"])
    assert saved["starred"] == starred["starred"] and saved["target_locator"] == message["target_locator"]
    log = api.call("work_log.list_entries", {"time_range": "all", "ledger_type": "all", "page": 1, "page_size": 500})
    rows = [row for row in log["rows"] if row.get("job_locator") == saved["target_locator"]]
    assert rows and any(row["job_locator"] == saved["target_locator"] for row in rows)
    assert api.call("work_log.resolve_job_locator", {"job_locator": saved["target_locator"]})["job_id"] == job
    artifact = api.call("library.get_artifact", {"artifact_id": paper["card_id"]})["artifact"]
    assert artifact["content_sha256"].casefold() == paper["card_hash"]

    folder = work / "state/profile/model_validation/model_call_ledger/executions"
    receipts = [read_json(path) for path in folder.glob("*.post.json")]
    receipts = [row for row in receipts if row.get("job_id") == job]
    assert receipts
    # The work log counts the task's model calls from the same receipts, each once.
    activity_row = next(row for row in rows if row["log_entry_id"] == "activity-" + job)
    assert activity_row["public_payload"]["model_calls"] == len(receipts), (activity_row["public_payload"], len(receipts))
    return {"job": job, "message": request["message_id"], "starred_in_history": saved["starred"],
            "log_entries": [row["log_entry_id"] for row in rows], "execution_receipts": len(receipts),
            "model_calls": activity_row["public_payload"]["model_calls"]}
