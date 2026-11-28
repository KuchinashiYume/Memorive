"""A conversation queued for refinement just as the queue's worker finds the queue empty is still refined.

The refinement queue (sessions/controller/refinement_queue.py) has one worker thread. When the worker
finds the queue empty it ends itself; a new item starts a new worker only when no worker is alive. An
item put in after the worker found the queue empty, but before it ended itself, found the worker alive,
started none, and waited until some later item started a worker. The same happened when the worker had
just dropped the queue because automatic refinement was off and it was switched on again at that moment.

The queue, its lock and the task store are the real ones; the inbox and the conversation are
stand-ins. Each queued task fails to start (its conversation changed since it was queued), which ends
it at once and closes its inbox card: a closed card shows that the queue took the item. A gate in the
queue holds the worker right after it found the queue empty, so the late item comes in at that moment.
"""
from __future__ import annotations

import queue
import threading

from memorive.desktop.current_task.refinement_tasks import SessionRefinementTaskStore
from memorive.sessions.controller.refinement_queue import RefinementQueueMixin
from memorive.sessions.controller.refinement_tasks import RefinementTasksMixin


class GatedQueue(queue.Queue):
    """Holds the first caller that finds the queue empty until the test lets it go on."""

    def __init__(self):
        super().__init__()
        self.armed = True
        self.reached = threading.Event()
        self.release = threading.Event()

    def get_nowait(self):
        try:
            return super().get_nowait()
        except queue.Empty:
            if self.armed:
                self.armed = False
                self.reached.set()
                assert self.release.wait(10)
            raise


class Queued(RefinementQueueMixin, RefinementTasksMixin):
    def __init__(self, root):
        self._refinement_task_manager = SessionRefinementTaskStore(root)
        self._refinement_lock = threading.RLock()
        self._refinement_queue = GatedQueue()
        self._refinement_queue_items = set()
        self._refinement_queue_worker = None
        self._refinement_workers = {}
        self._metrics = {"refinement_tasks_created": 0}
        self.auto_run = True
        self.closed_cards = []

    def _refinement_task_for_projection(self, projection_id):
        return self._refinement_task_manager.find_session_refinement_task(projection_id)

    def _notify_refinement_queue_projection(self, item_id):
        pass

    def _refinement_auto_run_enabled(self):
        return self.auto_run

    def _inbox_refinement_call(self, method, params):
        if method == "inbox.item_detail":
            return {"item_kind": "SESSION_REFINEMENT", "state": "QUEUED"}
        if method == "inbox.complete_session_refinement":
            self.closed_cards.append(params["item_id"])

    def _get_internal(self, projection_id):
        return {"provider_id": "test", "captured_at": "2026-11-21T00:00:00Z"}

    def _messages_for(self, row, presentation=False):
        return [{"role": "user", "text": "The conversation changed after it was queued."}], {"status": "COMPLETE"}

    def _refinement_source_content_allowed(self, row, messages, completeness):
        return True

    def _refinement_channel_messages(self, messages):
        return messages


def request(number):
    return {"item_id": f"item-{number}", "display_name": f"Conversation {number}",
            "local_projection_id": f"conversation-{number}", "source_snapshot_sha256": str(number) * 64,
            "selected_profile_ref": "model", "message_count": 1}


def test_an_item_queued_while_the_worker_ends_is_refined(tmp_path):
    queued = Queued(tmp_path / "refinement")
    queued._schedule_refinement_queue_item(request(1))
    worker = queued._refinement_queue_worker
    assert queued._refinement_queue.reached.wait(10)  # item 1 done, the worker found the queue empty
    queued._schedule_refinement_queue_item(request(2))
    queued._refinement_queue.release.set()
    worker.join(10)
    later = queued._refinement_queue_worker
    if later is not None:
        later.join(10)
    assert queued.closed_cards == ["item-1", "item-2"]
    assert queued._refinement_queue.empty() and queued._refinement_queue_items == set()
    assert queued._refinement_queue_worker is None


def test_an_item_queued_while_the_worker_drops_the_paused_queue_is_refined(tmp_path):
    queued = Queued(tmp_path / "refinement")
    queued.auto_run = False
    queued._refinement_queue_items.add("item-1")
    queued._refinement_queue.put(request(1))
    worker = threading.Thread(target=queued._drain_refinement_queue, daemon=True)
    queued._refinement_queue_worker = worker
    worker.start()
    assert queued._refinement_queue.reached.wait(10)  # the paused queue dropped, the worker about to end
    queued.auto_run = True
    queued._schedule_refinement_queue_item(request(2))
    queued._refinement_queue.release.set()
    worker.join(10)
    later = queued._refinement_queue_worker
    if later is not None:
        later.join(10)
    assert queued.closed_cards == ["item-2"]  # item 1 was dropped with the paused queue, never started
    assert queued._refinement_queue.empty() and queued._refinement_queue_items == set()
    assert queued._refinement_queue_worker is None
