"""Handing a presentation to the window, and writing down what became of it.

memorive/desktop/assistant decides what is to be shown and calls the presenter, from its own threads. What must be
shown exactly once is claimed first (assistant_presentation_receipt_v1.json); reading and writing that file stays off
the window's thread, which the main window shares.
"""
from __future__ import annotations

import queue
import threading
from typing import TYPE_CHECKING, Any, Callable

from desk_assistant.player import Presentation

if TYPE_CHECKING:
    from desk_assistant.window import PetWindow
    from memorive.desktop.api import ProductApi


class Receipts:
    """What the player reports, written one after the other by a thread of its own."""

    def __init__(self, write: Callable[[dict[str, Any]], Any]) -> None:
        self.errors = 0
        self._write = write
        self._waiting: queue.Queue[dict[str, Any] | None] = queue.Queue()
        threading.Thread(target=self._run, name="memorive-assistant-receipt-writer", daemon=True).start()

    def add(self, receipt: dict[str, Any]) -> None:
        self._waiting.put(receipt)

    def wait(self) -> None:
        self._waiting.join()

    def close(self) -> None:
        self._waiting.put(None)

    def _run(self) -> None:
        while (receipt := self._waiting.get()) is not None:
            try:
                self._write(receipt)
            except Exception:
                self.errors += 1
            finally:
                self._waiting.task_done()


class Presenter:
    def __init__(self, api: ProductApi, pet: PetWindow) -> None:
        self._api = api
        self._pet = pet

    def __call__(self, request: dict[str, Any]) -> dict[str, Any]:
        presentation = Presentation.of(request)
        claim_status, already_shown = self._claim(presentation)

        def show() -> dict[str, Any]:
            player = self._pet.player
            event = player.present(presentation, already_shown=already_shown, dragging=self._pet.drag is not None)
            return {
                "event": event,
                "animation_state": presentation.animation,
                "current_frame": player.frame,
                "base_frame": player.base_frame,
                "single_shot_started": event == "STARTED",
                "queued": event == "QUEUED",
                "terminal_coalesced": event == "COALESCED",
                "drag_preempted": event == "INTERRUPTED",
                "blink_queue_suppressed": event == "BLINK_QUEUE_SUPPRESSED",
                "queue_depth": len(player.queue),
                "deduplicated": event == "DEDUPLICATED",
                "reason_code": player.reason_code,
                "locator": presentation.locator,
                "durable_claim_status": claim_status,
                "timer_enabled": bool(self._pet.ticks.Enabled),
            }

        shown = self._pet.on_ui(show)
        event = shown.pop("event")
        try:
            self._api.record_assistant_presentation_receipt(
                presentation.receipt(event, started=event == "STARTED", repeated=event == "DEDUPLICATED"))
            receipt_status = "PASS"
        except Exception as error:
            receipt_status = "WARNING:" + type(error).__name__
        return {"schema_version": "DesktopAssistantNativePresentationReceipt-v1", **shown,
                "durable_receipt_status": receipt_status, "status": "PASS"}

    def _claim(self, presentation: Presentation) -> tuple[str, bool]:
        """Whether it was shown before. What cannot be claimed is not shown: it could show twice."""
        if presentation.delivery_id is None:
            return "NOT_REQUIRED", False
        try:
            claim = self._api.claim_assistant_presentation_delivery({
                "locator": presentation.locator,
                "reason_code": presentation.reason_code,
                "animation_state": presentation.motion,
                "delivery_id": presentation.delivery_id,
                "reduced_motion": presentation.reduced_motion,
            })
            return str(claim.get("status") or "INVALID"), claim.get("already_consumed") is True
        except Exception as error:
            return "BLOCKED:" + type(error).__name__, True
