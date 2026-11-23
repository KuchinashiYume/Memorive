"""Calling into a window's page."""
from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import webview


def evaluate_promise(window: webview.Window, script: str, timeout: float = 30.0) -> Any:
    completed = threading.Event()
    outcome: dict[str, Any] = {}
    def callback(value: Any) -> None:
        outcome["value"] = value
        completed.set()
    window.evaluate_js(script, callback=callback)
    if not completed.wait(timeout):
        raise TimeoutError("pywebview promise callback timed out")
    return outcome.get("value")
