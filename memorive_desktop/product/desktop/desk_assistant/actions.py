"""What a click on the desk assistant, or an item of its menu, does. Away from the window's thread: opening the main
window or a program takes its time.
"""
from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Any, Callable

if TYPE_CHECKING:
    from memorive.desktop.api import ProductApi

OPEN_MAIN = "OPEN_Desktop_MAIN"
OPEN_SETTINGS = "OPEN_DESKTOP_ASSISTANT_SETTINGS"
HIDE = "HIDE_DESKTOP_ASSISTANT"


class Actions:
    def __init__(self, api: ProductApi) -> None:
        self._api = api
        # what the last one did, for the self-check
        self.last: str | None = None
        self.last_status: str | None = None
        self.opened = 0  # how often the main window was opened
        self.last_opened: dict[str, Any] | None = None

    def run(self, action_id: str) -> None:
        self._in_background(action_id, lambda: self._run(action_id))

    def open_shortcut(self, target: str) -> None:
        """One of the person's own shortcuts: a program, a folder, a file or a web page."""
        self._in_background("EXTERNAL_SHORTCUT", lambda: self._api.assistant_launch_target({"target": target}).get("status"))

    def keep_place(self, x: int, y: int) -> None:
        """Remember where the person dragged it."""
        def move() -> str:
            self._api.assistant_move_window({"x": x, "y": y, "persist": True})
            return "PASS"
        self._in_background("PERSIST_PLACEMENT", move)

    def _run(self, action_id: str) -> str | None:
        receipt = self._api.assistant_shortcut({"action_id": action_id})
        if action_id == OPEN_MAIN:
            self.opened += 1
            self.last_opened = dict(receipt.get("main_window_focus") or {})
        return receipt.get("status")

    def _in_background(self, name: str, work: Callable[[], str | None]) -> None:
        def run() -> None:
            try:
                self.last_status = work()
            except Exception as error:
                self.last_status = "ERROR:" + type(error).__name__
            self.last = name
        threading.Thread(target=run, daemon=True).start()
