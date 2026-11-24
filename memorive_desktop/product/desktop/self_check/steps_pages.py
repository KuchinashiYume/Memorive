"""The steps of the self-check that are about the main window's pages."""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

from page_calls import evaluate_promise
from self_check.window_probes import capture_packaged_visual_qa, capture_window
from start_options import SELF_CHECK_SESSIONS
from webview_startup import log_webview_startup_event

if TYPE_CHECKING:
    from self_check.run import Run

PAGE_SCRIPT = Path(__file__).with_name("main_window.js")


def windows_are_loaded(run: Run) -> None:
    """The main window is loaded and takes dropped files, the desk assistant is set up."""
    if not run.window.events.loaded.wait(30):
        log_webview_startup_event(
            "product_window_loaded_timeout",
            timeout_seconds=30,
        )
        raise TimeoutError("product WebView2 loaded event timed out")
    if not run.drop_runtime["ready"].wait(15):
        raise TimeoutError("native inbox drop handler attach timed out")
    if not run.drop_runtime.get("attached"):
        raise RuntimeError(
            "native inbox drop handler did not attach: "
            + str(run.drop_runtime.get("attach_error") or "unknown")
        )
    if not run.desk_assistant.ready.wait(30):
        log_webview_startup_event(
            "assistant_window_ready_timeout",
            timeout_seconds=30,
        )
        raise TimeoutError("the desk assistant's window was not set up")


def a_conversation(run: Run) -> None:
    """One made-up conversation, as Codex stores it, where this run reads conversations from; the page reads it."""
    home = run.evidence_dir / SELF_CHECK_SESSIONS / "codex"
    start = datetime.now(timezone.utc).replace(hour=8, minute=0, second=0, microsecond=0) - timedelta(days=1)
    session_id, at = "01b00000-0000-7000-8000-0000000000c2", lambda seconds: (start + timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")
    rollout = home / "sessions" / start.strftime("%Y") / start.strftime("%m") / start.strftime("%d") / f"rollout-{session_id}.jsonl"
    rollout.parent.mkdir(parents=True)
    rows = [{"timestamp": at(0), "type": "session_meta", "payload": {"id": session_id, "cwd": "C:\\samples"}}]
    for seconds, (role, kind, text) in enumerate((("user", "input_text", "样例：整理三篇文章的要点。"),
                                                  ("assistant", "output_text", "样例：三篇文章的要点如下。")), start=1):
        rows.append({"timestamp": at(seconds), "type": "response_item",
                     "payload": {"type": "message", "role": role, "content": [{"type": kind, "text": text}]}})
    rollout.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
    with closing(sqlite3.connect(home / "state_5.sqlite")) as database, database:
        database.execute("CREATE TABLE threads (id TEXT PRIMARY KEY, rollout_path TEXT NOT NULL, created_at INTEGER NOT NULL, "
                         "updated_at INTEGER NOT NULL, cwd TEXT NOT NULL, title TEXT NOT NULL, preview TEXT NOT NULL, model TEXT)")
        database.execute("INSERT INTO threads VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (
            session_id, str(rollout), int(start.timestamp()), int(start.timestamp()) + 2, "C:\\samples",
            "整理三篇文章的要点（样例）", "样例：整理三篇文章的要点。", "sample-model"))
    run.sessions_read = evaluate_promise(run.window, "window.Memorive?.sessionsBridge.refreshLocalSessions()")


def pages_bootstrap(run: Run) -> None:
    """Every page gets its first data."""
    run.integrated_activation = run.window.evaluate_js("window.Memorive?.app.activate('work-log')")
    bridge_targets = (
        ("settings", "settingsBridge"),
        ("inbox", "inboxBridge"),
        ("current_task", "currentTaskBridge"),
        ("messages", "messagesBridge"),
        ("sessions", "sessionsBridge"),
        ("library", "libraryBridge"),
        ("work_log", "workLogBridge"),
    )
    run.bridge_bootstraps: dict[str, Any] = {}
    for key, global_name in bridge_targets:
        run.bridge_bootstraps[key] = evaluate_promise(
            run.window,
            f"Promise.resolve(window.Memorive?.[{json.dumps(global_name)}].bootstrap())",
        )
    evaluate_promise(run.window, "window.Memorive?.inboxBridge.refresh()")


def pages_are_used(run: Run) -> None:
    """The page script (main_window.js) goes through the pages as a person does."""
    pdf_runtime_inspect = run.window.evaluate_js(
        "({ready:Boolean(window.__Desktop_PDFJS_READY__),"
        "library:Boolean(window.pdfjsLib),worker:Boolean(window.pdfjsWorker),"
        "worker_handler:Boolean(window.pdfjsWorker?.WorkerMessageHandler),"
        "errors:window.__Desktop_PDFJS_ERRORS__||null})"
    )
    run.native_provider = "研究模型服务 · 本地验收 " + hashlib.sha256(os.urandom(16)).hexdigest()[:8]
    native_credential_input = os.urandom(24).hex()
    run.native_provider_2 = "异源校核服务 · 本地验收 " + hashlib.sha256(os.urandom(16)).hexdigest()[:8]
    native_credential_input_2 = os.urandom(24).hex()
    native_provider_3 = "开发者代码服务 · 本地验收 " + hashlib.sha256(os.urandom(16)).hexdigest()[:8]
    native_credential_input_3 = os.urandom(24).hex()
    native_settings_root = run.evidence_dir / "native-settings-directories"
    run.native_workspace_root = native_settings_root / "用户工作区"
    run.native_artifact_root = native_settings_root / "用户产物"
    run.native_obsidian_root = native_settings_root / "Research Vault"
    run.native_workspace_root.mkdir(parents=True)
    run.native_artifact_root.mkdir()
    (run.native_obsidian_root / ".obsidian").mkdir(parents=True)
    ui_script = PAGE_SCRIPT.read_text("utf-8").replace("__REAL_ITEM_ID__", json.dumps(run.native_pdf_item["item_id"]))
    ui_script = ui_script.replace("__CUSTOM_PROVIDER__", json.dumps(run.native_provider))
    ui_script = ui_script.replace("__CUSTOM_CREDENTIAL__", json.dumps(native_credential_input))
    ui_script = ui_script.replace("__CUSTOM_PROVIDER_2__", json.dumps(run.native_provider_2))
    ui_script = ui_script.replace("__CUSTOM_CREDENTIAL_2__", json.dumps(native_credential_input_2))
    ui_script = ui_script.replace("__CUSTOM_PROVIDER_3__", json.dumps(native_provider_3))
    ui_script = ui_script.replace("__CUSTOM_CREDENTIAL_3__", json.dumps(native_credential_input_3))
    ui_script = ui_script.replace("__WORKSPACE_ROOT__", json.dumps(str(run.native_workspace_root)))
    ui_script = ui_script.replace("__ARTIFACT_ROOT__", json.dumps(str(run.native_artifact_root)))
    ui_script = ui_script.replace("__OBSIDIAN_ROOT__", json.dumps(str(run.native_obsidian_root)))
    native_credential_input = ""
    native_credential_input_2 = ""
    native_credential_input_3 = ""
    run.ui_regression = evaluate_promise(run.window, ui_script, timeout=60.0)
    if not isinstance(run.ui_regression, dict) or "home" not in run.ui_regression:
        raise RuntimeError(
            "native UI regression script returned an error: "
            + json.dumps(
                {"ui": run.ui_regression, "pdf_runtime": pdf_runtime_inspect},
                ensure_ascii=False,
                default=str,
            )
        )
    run.directory_runtime_evidence = {
        "workspace_effective": str(run.api._effective_directory("workspace_root")),
        "artifact_effective": str(run.api._effective_directory("artifact_root")),
        "external_library_effective": str(run.api._effective_directory("external_library")),
        "external_library_test": run.api.test_external_library({
            "provider_kind": "OBSIDIAN",
            "display_name": "研究资料库",
            "root": str(run.native_obsidian_root),
        }),
    }


def routes_and_bridges(run: Run) -> None:
    """Every route opens and every page has its bridge."""
    run.route_sweep = run.window.evaluate_js("window.Memorive?.app.probeAll()")
    run.window.evaluate_js("window.Memorive?.app.activate('work-log')")
    run.bridge_inspect = run.window.evaluate_js("(() => { const names=['settingsBridge','inboxBridge','currentTaskBridge','messagesBridge','sessionsBridge','libraryBridge','workLogBridge']; return names.map((name) => { const bridge=window.Memorive?.[name]; const detail=bridge && typeof bridge.inspect==='function' ? bridge.inspect() : {}; return {name,present:Boolean(bridge),method_count:Number(detail.method_count||0),native_transport:detail.native_transport===true,binding_count:Number(detail.binding_count||0),bootstrapped:detail.bootstrapped===undefined ? null : Boolean(detail.bootstrapped)}; }); })()")


def pictures_and_dashboard(run: Run) -> None:
    """Pictures of the pages, and the model dashboard."""
    run.packaged_visual_qa = capture_packaged_visual_qa(run.window, run.evidence_dir, run.phase)
    run.window.evaluate_js("window.Memorive?.app.activate('work-log')")
    screenshot_path = run.evidence_dir / f"pywebview_product_{run.phase}.png"
    run.screenshot = capture_window(run.window, screenshot_path)
    run.dashboard_native = evaluate_promise(run.window, """(async () => {
          const ranking = await window.pywebview.api.model_dashboard({view:'ranking'});
          const billing = await window.pywebview.api.model_dashboard({view:'billing'});
          return {ranking_status:ranking.status, billing_status:billing.status,
            ranking_calls:ranking.data?.external_model_calls, billing_calls:billing.data?.external_model_calls,
            account_invoice:billing.data?.complete_account_invoice};
        })()""", timeout=60.0)
