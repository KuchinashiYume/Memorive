"""Files dropped on the main window: on the inbox they are imported, on the research chat they become attachments.

Only a native drop event names a file's full path; the page cannot read it. attach_inbox_drop_handler takes the
event, stages the files and hands them to the page. What went wrong is told to the page as a code.
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any

from page_calls import evaluate_promise

if TYPE_CHECKING:
    import webview
    from memorive.desktop.api import ProductApi


def new_drop_runtime() -> dict[str, Any]:
    """Whether the handler is attached, and what the last drops came to."""
    return {
        "ready": threading.Event(),
        "lock": threading.Lock(),
        "attached": False,
        "attach_error": None,
        "attempt_count": 0,
        "success_count": 0,
        "failure_count": 0,
        "last_receipt": None,
        "last_error": None,
        "element": None,
        "callback": None,
    }


def extract_inbox_drop_paths(event: Any) -> list[str]:
    if not isinstance(event, dict):
        raise RuntimeError("INBOX_DROP_LOCATOR_MISSING")
    transfer = event.get("dataTransfer")
    files = transfer.get("files") if isinstance(transfer, dict) else None
    if not isinstance(files, list) or not files:
        raise RuntimeError("INBOX_DROP_LOCATOR_MISSING")
    if len(files) > 32:
        raise RuntimeError("INBOX_DROP_TOO_MANY_FILES")
    paths: list[str] = []
    seen: set[str] = set()
    for file_projection in files:
        locator = file_projection.get("pywebviewFullPath") if isinstance(file_projection, dict) else None
        if not isinstance(locator, str) or not locator.strip() or "\x00" in locator:
            raise RuntimeError("INBOX_DROP_LOCATOR_MISSING")
        rendered = locator.strip()
        if not Path(rendered).is_absolute():
            raise RuntimeError("INBOX_DROP_LOCATOR_MISSING")
        identity = os.path.normcase(os.path.normpath(rendered))
        if identity not in seen:
            seen.add(identity)
            paths.append(rendered)
    if not paths:
        raise RuntimeError("INBOX_DROP_LOCATOR_MISSING")
    return paths


def process_inbox_drop_event(event: Any, api: ProductApi, window: webview.Window) -> dict[str, Any]:
    paths = extract_inbox_drop_paths(event)
    try:
        staged = api.stage_inbox_paths(paths)
    except Exception as error:
        raise RuntimeError("INBOX_DROP_STAGE_REJECTED") from error
    try:
        imported = evaluate_promise(
            window,
            "window.Memorive?.inboxBridge.acceptNativeDrop("
            + json.dumps(staged["paths"], ensure_ascii=False)
            + ")",
            timeout=60.0,
        )
    except Exception as error:
        raise RuntimeError("INBOX_DROP_IMPORT_FAILED") from error
    items = imported.get("items", []) if isinstance(imported, dict) else []
    item_ids = [
        row.get("item", {}).get("item_id")
        for row in items
        if isinstance(row, dict) and isinstance(row.get("item"), dict)
        and isinstance(row["item"].get("item_id"), str)
    ]
    return {
        "schema_version": "DesktopInboxNativeDropReceipt-v1",
        "status": "PASS",
        "source_file_count": len(paths),
        "staged_file_count": len(staged.get("paths", [])),
        "imported_item_count": len(item_ids),
        "item_ids": item_ids,
        "source_kind": "drop",
        "source_files_moved_or_deleted": int(imported.get("source_files_moved_or_deleted", -1)),
    }


def attach_inbox_drop_handler(window: webview.Window, api: ProductApi,
                              runtime: dict[str, Any]) -> None:
    try:
        # Bind the native full-path drop event to the whole product workspace.
        # A narrower body-only target lets WebView2 navigate to a dropped file
        # when it lands on the sidebar, header, inspector, or another gap.
        element = window.dom.get_element("#desktop-inbox-preview")
        if element is None:
            raise RuntimeError("INBOX_DROP_TARGET_NOT_FOUND")

        def on_drop(event: Any) -> dict[str, Any]:
            with runtime["lock"]:
                runtime["attempt_count"] += 1
                try:
                    receipt = process_inbox_drop_event(event, api, window)
                    runtime["success_count"] += 1
                    runtime["last_receipt"] = receipt
                    runtime["last_error"] = None
                    return receipt
                except Exception as error:
                    reason_code = str(error)
                    if reason_code not in {
                        "INBOX_DROP_LOCATOR_MISSING", "INBOX_DROP_TOO_MANY_FILES",
                        "INBOX_DROP_STAGE_REJECTED", "INBOX_DROP_IMPORT_FAILED",
                    }:
                        reason_code = "INBOX_DROP_IMPORT_FAILED"
                    runtime["failure_count"] += 1
                    runtime["last_error"] = reason_code
                    window.evaluate_js(
                        "window.Memorive?.inboxBridge.reportNativeDropFailure("
                        + json.dumps(reason_code)
                        + ")"
                    )
                    raise RuntimeError(reason_code) from error

        research_element = window.dom.get_element("#desktop-chat-preview")
        if research_element is not None:
            def on_research_drop(event):
                try:
                    paths = extract_inbox_drop_paths(event)
                    staged = api.stage_inbox_paths(paths)
                    return evaluate_promise(window, "window.Memorive?.chat.importFiles(" + json.dumps(staged["paths"],ensure_ascii=False) + ")",timeout=30)
                except Exception as error:
                    window.evaluate_js("window.Memorive?.chat?.reportImportFailure(" + json.dumps(str(error)[:120]) + ")")
                    return {"status":"ERROR","reason":str(error)[:120]}
            research_element.on("drop",on_research_drop)
            runtime["research_element"]=research_element
            runtime["research_callback"]=on_research_drop
            runtime["research_attached"]=True

        element.on("drop", on_drop)
        runtime["element"] = element
        runtime["callback"] = on_drop
        runtime["attached"] = True
        runtime["attach_error"] = None
    except Exception as error:
        runtime["attached"] = False
        runtime["attach_error"] = type(error).__name__
    finally:
        runtime["ready"].set()
