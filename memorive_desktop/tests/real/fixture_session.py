"""Create a session from a real answer and preserve its review alongside its source paper."""
from datetime import datetime, timezone
import json
import time
import uuid

from fixture_processing import read_json, save_json


def write_session(work, research):
    checkpoint = work / "session-preparation.json"
    linked = read_json(checkpoint).get("answer") if checkpoint.exists() else None
    answers = [*research["questions"].values(), *research.get("prior_table_answers", {}).values()]
    entry = next(row for row in answers if row.get("citations") and (not linked or row["answer_id"] == linked))
    source = work / "session-sources/codex_home"
    identity = str(uuid.uuid5(uuid.NAMESPACE_URL, entry["answer_id"]))
    title = entry["question"][:110]
    index = source / "session_index.jsonl"
    if not index.exists():
        now = datetime.now(timezone.utc)
        stamp = now.strftime("%Y-%m-%dT%H-%M-%S")
        archive = source / "sessions" / now.strftime("%Y/%m/%d") / f"rollout-{stamp}-{identity}.jsonl"
        archive.parent.mkdir(parents=True, exist_ok=True)
        records = [{"type": "session_meta", "payload": {"id": identity}}]
        for role, content in (("user", entry["question"]), ("assistant", entry["text"])):
            block = "input_text" if role == "user" else "output_text"
            records.append({"type": "response_item", "payload": {"type": "message", "role": role,
                            "content": [{"type": block, "text": content}]}})
        archive.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in records), encoding="utf-8")
        index.write_text(json.dumps({"id": identity, "thread_name": title, "updated_at": now.isoformat()},
                                    ensure_ascii=False) + "\n", encoding="utf-8")
    return title, entry


def prepare_session(api, work, research, refs):
    title, entry = write_session(work, research)
    for _ in range(2):
        api.call("sessions.refresh", {})
        rows = api.call("sessions.list", {"source": "codex"})["rows"]
        matching = [row for row in rows if row["title"] == title]
        assert len(matching) == 1
        projection = matching[0]["local_projection_id"]
        messages = api.call("sessions.get", {"local_projection_id": projection})["messages"]
        assert [(m["role"], m["content"]) for m in messages] == [("user", entry["question"]), ("assistant", entry["text"])]
    journal = work / "session-preparation.json"
    record = read_json(journal) if journal.exists() else {}
    if "job" not in record:
        api.call("sessions.refinement_settings_save", {"profile_ref": refs["claude-code"],
                 "include_tasks": True, "include_risks": True})
        receipt = api.call("sessions.refine", {"local_projection_id": projection})
        record.update(projection=projection, job=receipt["job_id"], inbox_item=receipt.get("inbox_item_id"),
                      answer=entry["answer_id"], message_count=len(messages))
        save_json(journal, record)
    status = lambda: api.call("sessions.refinement_get", {"local_projection_id": projection})
    current = status()
    if current["status"] in {"TASK_QUEUED", "INBOX_QUEUED"}:
        api.call("inbox.set_auto_run", {"enabled": True})
    deadline = time.monotonic() + 600
    while time.monotonic() < deadline:
        current = status()
        if current.get("draft"):
            break
        assert current["status"] not in {"INBOX_FAILED", "TASK_FAILED", "TASK_CANCELLED"}, (current["status"], current.get("task"))
        time.sleep(1)
    draft = current.get("draft")
    assert draft and draft["task_id"] == record["job"], current["status"]
    items = draft["brief"]["items"]
    assert items and all(item.get("message_refs") for item in items)
    review = api.call("library.refinement_review", {"draft_id": draft["draft_id"]})
    assert review["status"] == "PASS"
    edited = api.call("library.edit_refinement_item", {"artifact_id": review["artifact_id"], "item": 0,
                     "edit": {"text": "Checked against the source conversation. " + items[0]["text"][:480]}})
    assert edited["edits"]["0"]["text"].endswith(items[0]["text"][:480])
    record.update(draft=draft["draft_id"], artifact=review["artifact_id"], source_hash=draft["source_snapshot_sha256"],
                  edit=edited["edits"]["0"]["text"])
    save_json(journal, record)
    api.call("inbox.set_auto_run", {"enabled": False})
    return record


def annotate_reports(api, papers):
    reports = []
    candidates = []
    for paper in papers:
        job = api.call("review.job", {"job_id": paper["job"]})
        assert job["data_report_id"], paper["job"]
        for kind in ("data", "logic"):
            report_id = job.get(kind + "_report_id")
            if not report_id:
                continue
            report = api.call("review.report", {"report_id": report_id})["report"]
            assert report["original_document_sha256"].casefold() == paper["sha256"]
            assert report["source_sha256"].casefold() == paper["raw_hash"]
            reports.append({"id": report_id, "kind": kind, "job": paper["job"], "sha256": report["report_sha256"],
                            "findings": len(report["findings"]), "scope": report["scope"]})
            if report["findings"]:
                candidates.append((kind, report, report["findings"][0]))
    note = None
    if candidates:
        _, report, finding = sorted(candidates, key=lambda candidate: candidate[0] != "logic")[0]
        note = api.call("review.disposition", {"report_id": report["report_id"], "finding_id": finding["finding_id"],
                        "action": "DEFERRED", "reason": "Retain for human review against the cited source page.",
                        "evidence": "", "operation_id": "fixture-note-" + report["report_sha256"][:24]})
        again = api.call("review.report", {"report_id": report["report_id"]})
        assert again["report"]["report_sha256"] == note["report_sha256"] and note in again["dispositions"]
    return {"reports": reports, "note": note}
