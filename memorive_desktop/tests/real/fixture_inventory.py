"""Read page counts and stable locators from a copy through the desktop API."""
from collections import Counter
from datetime import datetime, timezone


def inventory(api, catalog):
    project = catalog["research"]["project"]
    state = api.call("memo.state", {"project": project})
    filters = {"all": "all", "done": "complete", "abnormal": "error", "pending": "pending"}
    library = {label: api.call("library.list_artifacts", {"view": "literature", "status_filter": group})["total_count"]
               for label, group in filters.items()}
    tasks = api.call("current_task.list", {})
    groups = {key: tasks.get(key, []) for key in ("visual_bindings", "production_bindings", "refinement_bindings",
                                                  "research_bindings", "console_bindings", "history_bindings")}
    def identity(row):
        return row.get("job_id") or row.get("run_id") or row.get("run") or row.get("id")
    all_rows = [row for items in groups.values() for row in items]
    history = {identity(row) for row in all_rows if row.get("collection_state") == "HISTORY"}
    active = {identity(row) for row in all_rows if row.get("collection_state") != "HISTORY"
              and not row.get("execution_waiting")}
    active.discard(None)
    history.discard(None)
    messages = api.call("messages.list", {})["rows"]
    severity = Counter(row.get("severity") for row in messages)
    return {"read_at": datetime.now(timezone.utc).isoformat(), "library": library,
            "tasks_history": len(history), "tasks_current": len(active - history), "task_groups": {
                key: [{"id": identity(row), "kind": row.get("workflow_kind"), "state": row.get("control_state"),
                       "collection": row.get("collection_state"), "since": row.get("history_at")} for row in rows]
                for key, rows in groups.items()},
            "inbox": api.call("inbox.projection", {})["visible_count"],
            "messages": {"success": severity["GREEN"], "review": severity["YELLOW"], "error": severity["RED"],
                         "other": sum(v for k, v in severity.items() if k not in {"GREEN", "YELLOW", "RED"})},
            "messages_by_severity": dict(severity), "message_evidence": [
                 {k: row.get(k) for k in ("message_id", "collection_state", "severity", "status_axes", "target_locator", "starred")}
                 for row in messages],
            "threads": sum(not t.get("archived") for t in state["threads"]),
            "threads_archived": sum(bool(t.get("archived")) for t in state["threads"]),
            "sessions": [{"id": r["local_projection_id"], "title": r["title"]} for r in api.call("sessions.list", {"source": "codex"})["rows"]],
            "knowledge": [{"id": n["id"], "state": n["state"], "artifact_id": n.get("artifact_id")} for n in state["feedback"]],
            "documents": [{"card": p["card_id"], "job": p["job"], "status": api.call("library.get_artifact",
                {"artifact_id": p["card_id"]})["artifact"]["status"]} for p in catalog["papers"]]}
