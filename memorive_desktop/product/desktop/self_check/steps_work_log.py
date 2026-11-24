"""The step of the self-check that is about the work log."""
from __future__ import annotations

import json
from typing import TYPE_CHECKING

from page_calls import evaluate_promise

if TYPE_CHECKING:
    from self_check.run import Run


def work_log(run: Run) -> None:
    """The work log is read, filtered, exported and restored after made-up faults."""
    run.window.evaluate_js("window.Memorive?.app.activate('work-log')")
    run.bootstrap = run.bridge_bootstraps["work_log"]
    run.typed = evaluate_promise(run.window, "window.Memorive?.productBridge.dispatch('navigation.select',{route:'work-log'},'native-smoke')")
    run.contract = evaluate_promise(run.window, "window.pywebview.api.call('work_log.get_contract',{})")
    run.all_rows = evaluate_promise(run.window, "window.pywebview.api.call('work_log.list_entries',{page_size:500})")
    run.branch = evaluate_promise(run.window, "window.pywebview.api.call('work_log.list_entries',{ledger_type:'branch',page_size:500})")
    run.central = evaluate_promise(run.window, "window.pywebview.api.call('work_log.list_entries',{ledger_type:'central',page_size:500})")
    first = run.branch["rows"][0]
    partial = next(row for row in run.branch["rows"] if row["parse_status"] == "partial")
    run.searched = evaluate_promise(run.window, f"window.pywebview.api.call('work_log.list_entries',{{search:{json.dumps(partial['title'])},page_size:500}})")
    run.detail = evaluate_promise(run.window, f"window.pywebview.api.call('work_log.get_entry',{{log_entry_id:{json.dumps(first['log_entry_id'])}}})")
    run.milestones = evaluate_promise(run.window, "window.pywebview.api.call('work_log.get_milestones',{log_entry_id:'SHARED/CENTRAL/2026-08-23'})")
    run.selected = evaluate_promise(run.window, f"window.pywebview.api.call('work_log.select',{{log_entry_id:{json.dumps(first['log_entry_id'])}}})")
    run.filtered = evaluate_promise(run.window, "window.pywebview.api.call('work_log.set_filter',{time_range:'today',ledger_type:'branch'})")
    run.job = evaluate_promise(run.window, f"window.pywebview.api.call('work_log.resolve_job_locator',{{job_locator:{json.dumps(first['job_locator'])}}})")
    run.evidence = evaluate_promise(run.window, f"window.pywebview.api.call('work_log.resolve_evidence_locator',{{evidence_locator:{json.dumps(first['evidence_locators'][0])}}})")
    run.sources = evaluate_promise(run.window, "window.pywebview.api.call('work_log.get_source_status',{})")
    run.refreshed = evaluate_promise(run.window, "window.pywebview.api.call('work_log.refresh',{})")
    run.preview = evaluate_promise(run.window, "window.pywebview.api.call('work_log.export_preview',{ledger_type:'branch'})")
    export_id = f"native-{run.phase.lower()}"
    run.exported = evaluate_promise(run.window, f"window.pywebview.api.call('work_log.export_redacted_view',{{export_id:{json.dumps(export_id)},ledger_type:'branch'}})")
    run.verified = evaluate_promise(run.window, f"window.pywebview.api.call('work_log.verify_export',{{export_id:{json.dumps(export_id)}}})")
    fault_names = ['duplicate','out_of_order','gap','clock_skew','large_stream','corrupt_event','missing_locator','export_write_failure']
    run.faults = [evaluate_promise(run.window, f"window.pywebview.api.call('work_log.inject_fault',{{fault:{json.dumps(name)}}})") for name in fault_names]
    run.restored = evaluate_promise(run.window, "window.pywebview.api.call('work_log.restore',{})")
    run.effects = evaluate_promise(run.window, "window.pywebview.api.call('work_log.effect_metrics',{})")
    run.control = evaluate_promise(run.window, "window.pywebview.api.get_control_state()")
    run.status = evaluate_promise(run.window, "window.pywebview.api.get_runtime_status()")
