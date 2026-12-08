"""What became of a document task, read from its records: the plan it ran, how the card check (04) and the
analysis check (08) ran, where it failed, and which of its products are missing now. The task page
(desktop/current_task/product_controller.py), the inbox's processed list and the library's paper rows show it;
nothing here changes a task.

Data: the definition and config frozen in the job, the task's own choices (TaskControlStore overrides),
worker_result.json (what was delivered), worker_failure_receipt.json (where it failed) and
worker_terminal_receipt.json (whether its card was registered as a version of its paper) in the job folder. A
record that is missing is an older task's (shown as not recorded); one that is there and cannot be read is named in
record_problems with the kind of error, and its parts are shown as unreadable, not as missing.
Whether a product file is there is read when asked, from the place the products are now.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

from memorive.platform.clock import utc_now
from memorive.platform.folders import product_relative
from memorive.documents.workflow.contracts import ANALYSIS_FOR_CARD, ANALYSIS_KINDS, expected_products, processing_plan

CHECK_NODES = ("04_CARD_CROSS_CHECK", "08_JUDGMENT_CROSS_CHECK")


def _read(path: Path, problems: list[dict[str, str]]) -> Mapping[str, Any] | None:
    """A worker record: {} when it was never written, None (noted in problems) when it is there and unreadable."""
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as error:
        problems.append({"record": path.name, "error": type(error).__name__})
        return None
    if not isinstance(value, Mapping):
        problems.append({"record": path.name, "error": "NOT_AN_OBJECT"})
        return None
    return value


def _content(job: Mapping[str, Any], name: str) -> Mapping[str, Any]:
    value = (job.get("snapshots") or {}).get(name, {}).get("content", {})
    return value if isinstance(value, Mapping) else {}


def task_outcome(job: Mapping[str, Any], job_folder: Path, *, overrides: Mapping[str, Any] | None = None,
                 products: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """The outcome of a document job. job_folder holds its worker records; overrides are the task's own step
    choices; products is product_availability()'s answer, when the caller looked at the files."""
    definition = _content(job, "workflow_definition")
    try:
        plan = processing_plan(definition)
    except ValueError:
        plan = None   # a plan of a newer version: shown as unknown, never guessed
    state = str(job.get("control_state") or "").upper()
    ids = [str(row.get("node_id")) for row in definition.get("nodes", []) if isinstance(row, Mapping)]
    problems: list[dict[str, str]] = []
    result = _read(job_folder / "worker_result.json", problems) if state == "SUCCEEDED" else {}
    # Only an absent or null field is "not recorded"; any other value has to be of the shape that is read.
    delivered = (result or {}).get("metrics")
    delivered = {} if delivered is None else delivered
    recorded_checks = delivered.get("checks") if isinstance(delivered, Mapping) else delivered
    recorded_checks = {} if recorded_checks is None else recorded_checks
    if result is not None and not isinstance(recorded_checks, Mapping):
        problems.append({"record": "worker_result.json", "error": "METRICS_INVALID"})
    unreadable = bool(problems)
    delivered = {} if unreadable else delivered
    config = _content(job, "workflow_config").get("nodes", {})
    checks = {}
    for node_id in CHECK_NODES:
        if node_id not in ids:
            continue   # not in the plan: no check to show
        recorded = None if unreadable else recorded_checks.get(node_id)
        own = (overrides or {}).get(node_id, {})
        if isinstance(recorded, Mapping):
            checks[node_id] = dict(recorded)
        elif isinstance(own, Mapping) and own.get("enabled") is False:
            checks[node_id] = {"outcome": "SET_TO_SKIP", "chosen_in": "TASK"}
        elif isinstance(config.get(node_id), Mapping) and config[node_id].get("enabled") is False:
            checks[node_id] = {"outcome": "SET_TO_SKIP", "chosen_in": "WORKFLOW"}
        elif unreadable:
            checks[node_id] = {"outcome": "RECORD_UNREADABLE"}
        elif state == "SUCCEEDED":
            # COMPATIBILITY (兼容): a task delivered before v2.10 did not record how its checks ran.
            checks[node_id] = {"outcome": "NOT_RECORDED"}
    failure = (_read(job_folder / "worker_failure_receipt.json", problems) if state == "FAILED" else {}) or {}
    ended = (_read(job_folder / "worker_terminal_receipt.json", problems) if state == "SUCCEEDED" else {}) or {}
    registration = {"registered": "REGISTERED", "pending_recovery": "PENDING_RECOVERY"}.get(ended.get("entry_registration"))
    outcome = {
        "schema_version": "CoreTaskOutcome-v1",
        "plan": None if plan is None else {"version": plan["version"], "kind": plan["kind"]},
        "analysis_disposition": None if plan is None else ("PLANNED" if plan["kind"] in ANALYSIS_KINDS else "NOT_PLANNED"),
        "checks": checks,
        "control_state": state,
        # Every plan delivers while its last step (09) is still open, so the receipt names that step; delivery
        # belongs to no step.
        "failed_node_id": None if failure.get("failure_stage") == "delivery" else failure.get("error_node_id"),
        "failure_stage": failure.get("failure_stage"),
        "reason_code": failure.get("reason_code"),
        "products": None,
        "missing_products": [],
        "products_checked_at": None,
        "record_problems": problems,
        # Whether the delivered card is a version of its paper: REGISTERED, PENDING_RECOVERY (the card is saved, its
        # registration waits; registering it calls no model) or None (no card, or a task before this was recorded).
        "entry_registration": {"state": registration,
                               "reason_code": (ended.get("entry_registration_retry") or {}).get("reason_code"),
                               "card_ref": (ended.get("entry_registration_retry") or {}).get("card_ref")},
    }
    if plan is not None and plan["kind"] == ANALYSIS_FOR_CARD:
        # An analysis asked of a card (card_analysis.py): the version it delivered, from the same record, or None.
        outcome["analysis_version"] = (delivered.get("analysis_versions") or [None])[0]
    if products is not None:
        outcome.update(products=dict(products["products"]), products_checked_at=products["checked_at"],
                       missing_products=[artifact_id for artifact_id, row in products["products"].items()
                                         if row["availability"] == "MISSING"])
    return outcome


def job_outcome(job: Mapping[str, Any], places: Any, *, overrides: Mapping[str, Any] | None = None,
                look_for_files: bool = True) -> dict[str, Any]:
    """task_outcome() of a job, its records read from places (platform/folders/places.py); with
    look_for_files, a delivered job's product files are looked for now."""
    job_id = str(job.get("job_id") or "")
    products = None
    if look_for_files and str(job.get("control_state") or "").upper() == "SUCCEEDED":
        products = product_availability(job, None if places.offline(job_id) else places.products(job_id))
    outcome = task_outcome(job, places.job(job_id), overrides=overrides, products=products)
    waiting = outcome["entry_registration"]
    if waiting["state"] == "PENDING_RECOVERY" and isinstance(waiting["card_ref"], Mapping):
        # Registered since, by a refresh of the library: the receipt keeps what happened when the task ended. A card,
        # once it is a version of its paper; an analysis asked of a card (its card_ref names that card), once that
        # card's version holds the analysis this task delivered (product_controller.py adds the same record).
        from memorive.documents.library.card_versions import FOLDER, CardVersionDamaged, CardVersions, card_version_id
        versions = CardVersions(places.library / FOLDER)
        source, version = str(waiting["card_ref"]["source_sha256"]), card_version_id(waiting["card_ref"])
        try:
            if (outcome["plan"] or {}).get("kind") == ANALYSIS_FOR_CARD:
                kept = (versions.read_version(source, version) or {}).get("analysis_versions") or []
                registered = outcome.get("analysis_version") is not None and outcome["analysis_version"] in kept
            else:
                paper = versions.list_versions(source) or {}
                registered = version in {str(v["card_version_id"]).lower() for v in paper.get("versions") or []}
        except (CardVersionDamaged, KeyError, OSError):
            registered = False
        if registered:
            waiting.update(state="REGISTERED", reason_code=None)
    return outcome


def product_availability(job: Mapping[str, Any], products_root: Path | None) -> dict[str, Any]:
    """Each product a delivered job should have: AVAILABLE, MISSING (BINDING_MISSING: never bound;
    FILE_MISSING: bound, the file is gone) or OFFLINE (products_root None: its storage location cannot be
    reached). A job not delivered has none to look for. Content hashes are checked when a file is opened."""
    job_id = str(job.get("job_id") or "")
    bindings = {str(row.get("artifact_id")): row for row in job.get("artifact_bindings") or [] if isinstance(row, Mapping)}
    rows: dict[str, dict[str, Any]] = {}
    if str(job.get("control_state") or "").upper() == "SUCCEEDED":
        definition = _content(job, "workflow_definition")
        held = bool(_content(job, "resolved_task_input").get("held_elsewhere"))
        try:
            expected = expected_products(definition, held_elsewhere=held)
        except ValueError:
            expected = ()
        for artifact_id in expected:
            if artifact_id not in bindings:
                rows[artifact_id] = {"availability": "MISSING", "reason": "BINDING_MISSING"}
    for artifact_id, binding in bindings.items():
        if products_root is None:
            rows[artifact_id] = {"availability": "OFFLINE", "reason": "STORAGE_LOCATION_OFFLINE"}
            continue
        relative = product_relative(job_id, str(binding.get("locator") or ""))
        present = relative is not None and (products_root / relative).is_file()
        rows[artifact_id] = ({"availability": "AVAILABLE", "reason": None} if present
                             else {"availability": "MISSING", "reason": "FILE_MISSING"})
    return {"products": rows, "checked_at": utc_now()}
