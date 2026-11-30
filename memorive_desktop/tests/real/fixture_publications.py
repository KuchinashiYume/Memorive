"""Prepare a real comparison group and a report from the library's completed events."""
from datetime import datetime, timedelta
import time

from fixture_processing import read_json, save_json


def await_result(api, run_id):
    deadline = time.monotonic() + 900
    while time.monotonic() < deadline:
        run = api.call("research.get", {"run_id": run_id})
        if run["status"] not in {"QUEUED", "RUNNING"}:
            assert run["status"] in {"SUCCEEDED", "PARTIAL"}, (run_id, run["status"], run.get("reason"), run.get("error"))
            return run
        time.sleep(1)
    raise AssertionError(f"research run still active: {run_id}")


def prepare_publications(api, work, papers, anchors, research, refs):
    from memorive.research.reports.policy import ZONE

    journal = work / "publications-preparation.json"
    record = read_json(journal) if journal.exists() else {}
    settings = api.call("memo.state", {"project": research["project"]})["settings"]
    model = refs["claude-code"]
    if settings.get("profile_ref") != model:
        api.call("memo.settings_save", {"config": {"profile_ref": model}, "expected_revision": settings["revision"]})
    pair = (anchors.get("comparison") or {}).get("source_sha256", [p["sha256"] for p in papers[:2]])
    chosen = [p for p in papers if p["sha256"] in pair]
    jobs = {p["job"] for p in chosen}
    if len(jobs) >= 2:
        groups = api.call("opportunities.groups", {})
        group = next((g for g in groups["groups"] if {p["job_id"] for p in g["papers"]} == jobs), None)
        if not group:
            groups = api.call("opportunities.group_save", {"job_ids": sorted(jobs), "expected_revision": groups["revision"]})
            group = next(g for g in groups["groups"] if {p["job_id"] for p in g["papers"]} == jobs)
        run = api.call("opportunities.find", {"group_id": group["group_id"], "request_id": "fixture-" + group["group_id"],
                       "focus": "Compare the measurement conditions supported by these papers."})
        complete = await_result(api, run["run_id"])
        result = complete["result"]
        assert result["paper_count"] == len(jobs) and set(result["group"]["job_ids"]) == jobs
        assert {h.casefold() for h in result["card_sha256s"]} == {p["card_hash"] for p in chosen}
        record["comparison"] = {"group": group["group_id"], "job_ids": sorted(jobs), "run": run["run_id"],
                                "status": complete["status"], "candidates": len(result["opportunities"])}
        save_json(journal, record)
    model_config = api.call("research.workflow_get", {})
    if model_config["config"]["daily"] != model:
        api.call("research.workflow_save", {"config": dict(model_config["config"], daily=model),
                 "expected_revision": model_config["revision"]})
    now = datetime.now(ZONE)
    # Exercise the first closed reporting period after these real events, on a disposable profile.
    # The clock seam affects the report cutoff only; source dates, task identities and contents are real.
    cutoff = (now + timedelta(days=1)).replace(hour=0, minute=5, second=0, microsecond=0)
    original_clock = api._research.report_clock
    api._research.report_clock = lambda: cutoff
    try:
        run = api.call("research.start", {"kind": "report", "period": "daily",
                       "request_id": "fixture-report-" + research["project"][-24:]})
        complete = await_result(api, run["run_id"])
    finally:
        api._research.report_clock = original_clock
    result = complete["result"]
    assert result["material_progress_count"] >= len(papers)
    record["report"] = {"run": run["run_id"], "window_start": result["window_start"], "window_end": result["window_end"],
                        "test_cutoff": cutoff.isoformat(), "material_progress_count": result["material_progress_count"],
                        "narrative_status": result.get("narrative_status"), "source_event_count": result["source_event_count"]}
    save_json(journal, record)
    return record
