"""A presenter still running while a second delivery finishes keeps its own sequence."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import threading

from memorive.desktop.settings.contracts import default_settings


def test_delayed_presenter_keeps_the_sequence_assigned_to_its_delivery(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "product" / "desktop"))
    from memorive.desktop.api.notifications import NotificationsMixin

    api = NotificationsMixin()
    api._lock = threading.RLock()
    api._notification_delivery_count = 0
    api._notification_presenter = None
    prefs = default_settings()["preferences"]
    prefs.update(do_not_disturb_start="00:00", do_not_disturb_end="00:00",
                 notifications_enabled=True, task_complete_notification=True, task_error_notification=True)
    api._current_preferences = lambda: prefs
    entered = threading.Event()
    release = threading.Event()
    def present(plan):
        if plan["kind"] == "COMPLETE":
            entered.set()
            assert release.wait(8)
        return {"presented": plan["kind"]}
    api.attach_notification_presenter(present)

    with ThreadPoolExecutor(max_workers=2) as workers:
        pending = workers.submit(api.test_windows_notification, {"kind": "COMPLETE"})
        assert entered.wait(8)
        try:
            second = workers.submit(api.test_windows_notification, {"kind": "ERROR"}).result(timeout=5)
        finally:
            release.set()
        first = pending.result(timeout=5)
    assert [first["delivery_sequence"], second["delivery_sequence"]] == [1, 2]
    assert [first["presenter_result"], second["presenter_result"]] == [{"presented": "COMPLETE"}, {"presented": "ERROR"}]
    prefs["notifications_enabled"] = False
    third = api.test_windows_notification({"kind": "COMPLETE"})
    assert (third["status"], third["delivery_sequence"], third["windows_presenter_called"]) == ("BLOCKED_DISABLED", 3, False)
    prefs["notifications_enabled"] = True
    api._notification_presenter = None
    fourth = api.test_windows_notification({"kind": "ERROR"})
    assert (fourth["status"], fourth["delivery_sequence"]) == ("BLOCKED_UNAVAILABLE", 4)
