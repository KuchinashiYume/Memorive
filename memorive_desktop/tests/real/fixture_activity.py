"""Follow one completed document through the ledger, work log, messages and accounting panel."""
from datetime import datetime
from unittest.mock import patch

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
    # A sealed library can be opened years later. Its own settlement date selects its billing window.
    recorded = max(datetime.fromisoformat(row["recorded_at"].replace("Z", "+00:00")) for row in receipts)
    class LedgerDay(datetime):
        @classmethod
        def now(cls, tz=None):
            return recorded.astimezone(tz) if tz else recorded.astimezone().replace(tzinfo=None)
    with patch("memorive.desktop.accounting.projection.datetime", LedgerDay):
        view = api.call("accounting.get_projection_v3", {"scope": "CURRENT_JOB", "current_job_id": job,
                        "time_range": "7D", "group_by": "MODEL_PROFILE", "model_profile_ref": "ALL", "preferred_currency": "CNY"})
    assert view["scope_capabilities"]["current_job"]["status"] == "READY"
    known = [row["execution_receipt"].get("token_usage") or {} for row in receipts]
    expected = {"input": sum(usage.get("prompt_tokens") or 0 for usage in known),
                "output": sum(usage.get("completion_tokens") or 0 for usage in known)}
    assert view["attempt_count"] == len(receipts), (view["attempt_count"], len(receipts))
    assert expected == {key: view["tokens"][key] for key in expected}
    return {"job": job, "message": request["message_id"], "starred_in_history": saved["starred"],
            "log_entries": [row["log_entry_id"] for row in rows], "execution_receipts": len(receipts),
            "accounting_tokens": expected, "display_cost": view["cost_display"], "unpriced_attempt_count": view["unpriced_attempt_count"]}
