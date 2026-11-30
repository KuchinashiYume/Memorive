"""Process caller-supplied PDFs through the inbox and capture the resulting tasks."""
from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import time


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path, body):
    temp = path.with_suffix(".new")
    temp.write_text(json.dumps(body, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, path)


@contextmanager
def product(work, desktop):
    from memorive.desktop.api import ProductApi
    env = {"MEMORIVE_OPS_ROOT":"ops", "MEMORIVE_VAULT_ROOT":"vault",
           "MEMORIVE_DOCUMENT_PROCESSING_CHROMA_ROOT":"chroma",
           "MEMORIVE_DOCUMENT_PROCESSING_SANDBOX_ROOT":"docsandbox"}
    previous = {key:os.environ.get(key) for key in env}
    try:
        for key, sub in env.items():
            path = work / sub
            path.mkdir(exist_ok=True)
            os.environ[key] = str(path)
        sources = {name:work / "session-sources" / name for name in ("claude_home", "codex_home")}
        for path in sources.values():
            path.mkdir(parents=True, exist_ok=True)
        api = ProductApi(work / "state", desktop / "source", desktop / "source/facade_method_binding.json",
                         system_effects_enabled=False, session_source_roots=sources, session_visible_ui_reader={})
        try:
            api.call("updates.preference", {"enabled":False})
            yield api
        finally:
            api.close()
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def configure(api, work):
    state = api.call("settings.get_state", {})
    settings = deepcopy(state["settings"])
    # This profile is created for fixture preparation. Only verified subscription CLIs and a
    # local embedding server may be bound to it.
    assert not settings["model_services"], "fixture profile contains metered model services"
    refs = {}
    for ident, variable in (("codex-cli", "MEMORIVE_TEST_WRITER"), ("claude-code", "MEMORIVE_TEST_REVIEWER")):
        model = os.environ[variable]
        effort = os.environ.get("MEMORIVE_TEST_WRITER_EFFORT", "low") if ident == "codex-cli" else ""
        service = next(row for row in settings["cli_services"] if row["config_id"] == ident)
        match = next((row for row in service["models"] if row["model_name"] == model
                      and row["connection_status"] == "AVAILABLE" and row.get("thinking_mode", "") == effort), None)
        if not (service["enabled"] and match):
            exe = os.environ[variable + "_EXE"]
            model_ref = f"cli:{ident}:{model}"
            service.update(enabled=True, executable=exe, connection_status="UNVERIFIED", models=[
                dict(profile_ref=model_ref, display_name=model, model_name=model,
                     thinking_mode=effort, connection_status="UNVERIFIED")])
            api.call("settings.save_cli_services", dict(cli_services=settings["cli_services"], mode="ADVANCED",
                                                        expected_revision=state["revision"]))
            identity = hashlib.sha256((model_ref + exe).encode()).hexdigest()[:40]
            job = api.call("settings.start_cli_verification", dict(config_id=ident, profile_ref=model_ref,
                                                                   idempotency_key="fixture-" + identity))
            while job["state"] == "RUNNING":
                time.sleep(1)
                job = api.call("settings.cli_verification_status", {"job_id":job["job_id"]})
            receipt = job.get("receipt") or {}
            save_json(work / (ident + "-verification.json"), receipt)
            assert receipt.get("status") == "AVAILABLE", (receipt.get("reason"), receipt.get("available_models"))
        else:
            model_ref = match["profile_ref"]
        refs[ident] = model_ref
        state = api.call("settings.get_state", {})
        settings = deepcopy(state["settings"])
    endpoint = next(row for row in api.call("local_models.list", {})["endpoints"] if row["kind"] == "ollama")
    assert api.call("local_models.verify", {"endpoint_id":endpoint["endpoint_id"]})["service_reachable"]
    models = api.call("local_models.list", {})["recognized_models"]
    embed = next((row for row in models if row["model_name"] == os.environ["MEMORIVE_TEST_EMBEDDING"] and
                  row["capability"] == "EMBEDDING" and row["execution_eligible"]), None)
    assert embed, "configured local embedding model is unavailable"
    refs["embedding"] = embed["profile_ref"]
    routes = {"chunk_embedding":refs["embedding"], "card_distill":refs["codex-cli"], "analysis":refs["claude-code"],
              "transport_review":refs["claude-code"], "judgment_review":refs["codex-cli"], "logic_review":refs["claude-code"]}
    for node in settings["workflow"]["nodes"]:
        if node["node_id"] in routes:
            node["profile_ref"] = routes[node["node_id"]]
            node["enabled"] = True
        if node["node_id"] == "ingest":
            node["profile_ref"] = "PARSER_PROFILE"
            node["fallback_profile_ref"] = refs["codex-cli"]
        if node["node_id"] == "data_review":
            node["enabled"] = True
    if settings != state["settings"]:
        preview = api.call("settings.preview", {"settings":settings})
        risks = preview.get("pending_risks", [])
        assert not preview.get("errors") and all(key.startswith("RETRY_LOW:") for key in risks), preview
        api.call("settings.save", {"settings":settings, "expected_revision":state["revision"], "confirmed_risk_ids":risks})
    return refs


def job_key(row):
    return row.get("job_id") or row.get("id") or row.get("run")


def job_state(row):
    value = row.get("state")
    return value.get("control_state") if isinstance(value, dict) else value or row.get("status")


def process_paper(api, paper, work, *, logic_review):
    digest = hashlib.sha256(paper.read_bytes()).hexdigest()
    journal = work / ("paper-" + digest + ".json")
    record = read_json(journal) if journal.exists() else {"sha256":digest}
    if record.get("status") == "complete":
        return record
    api.call("inbox.set_auto_run", {"enabled":False})
    if "item" not in record:
        staged = api.stage_inbox_paths([str(paper)])
        assert staged["sha256s"] == [digest.upper()]
        receipt = api.call("inbox.import_paths", {"paths":staged["paths"], "source_kind":"picker",
                                                 "request_id":"fixture-" + digest[:32]})
        item = receipt["items"][0]["item"]
        assert item["content_sha256"].lower() == digest
        record["item"] = item["item_id"]
        save_json(journal, record)
    if "job" not in record:
        if logic_review:
            api.call("inbox.set_logic_review", {"item_id":record["item"], "selected":True})
        detail = api.call("inbox.item_detail", {"item_id":record["item"]})
        if not detail.get("job_id"):
            api.call("inbox.dispatch", {"item_id":record["item"], "idempotency_key":"fixture-doc-" + digest[:32]})
        limit = time.monotonic() + 90
        while not detail.get("job_id") and time.monotonic() < limit:
            time.sleep(1)
            detail = api.call("inbox.item_detail", {"item_id":record["item"]})
        assert detail.get("job_id"), "the inbox item was not linked to a task"
        record["job"] = detail["job_id"]
        save_json(journal, record)
    deadline = time.monotonic() + 3600
    while time.monotonic() < deadline:
        tasks = api.call("current_task.list", {}).get("tasks", [])
        task = next((row for row in tasks if job_key(row) == record["job"]), None)
        state = job_state(task or {})
        if state != record.get("control_state"):
            record["control_state"] = state
            save_json(journal, record)
        if state in ("COMPLETED", "SUCCEEDED", "COMPLETE", "FAILED", "CANCELLED", "PAUSED", "NEEDS_REVIEW"):
            view = api.call("current_task.select_task", {"run":record["job"]})
            nodes = view["projection"]["graph"]["workflow_nodes"]
            record["nodes"] = [{k:node.get(k) for k in ("node_id", "state", "status")} for node in nodes]
            record["status"] = "complete" if state in ("COMPLETED", "SUCCEEDED", "COMPLETE") else "stopped"
            save_json(journal, record)
            assert record["status"] == "complete", (record["job"], state)
            return record
        time.sleep(3)
    raise AssertionError("the task did not reach a terminal state; its checkpoint was retained")
