"""Follow a planned toast click through the message navigator and a synthetic page."""
import json
from datetime import datetime
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

from memorive.desktop.messages.navigation import MessageNavigator
from memorive.desktop.messages.notifications import NotificationPlanner, SyntheticWindowsBridge
from memorive.desktop.messages.product_controller import MessagesProductController
from memorive.desktop.service.control_store import ControlStore
from memorive.desktop.service.locator import StableLocatorResolver
from memorive.desktop.settings.contracts import default_settings


@pytest.mark.parametrize("kind,by_message,open_target,available,legacy,route", [
    ("job", True, False, True, False, "messages"),
    ("job", True, True, True, False, "current-task"),
    ("attempt", True, True, True, False, "current-task"),
    ("artifact", True, True, True, False, "library"),
    ("event", False, True, True, False, "work-log"),
    ("artifact", True, True, False, False, "messages"),
    ("job", True, True, True, True, "current-task"),
    ("action", True, True, True, False, "messages"),
])
def test_activation_agrees_with_preference_resolved_object_and_visible_page(
        tmp_path, monkeypatch, kind, by_message, open_target, available, legacy, route):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "product" / "desktop"))
    from memorive.desktop.api.notifications import NotificationsMixin
    from notification_runtime import plan_windows_notification

    key = "syn-" + kind
    locator = "memorive://" + kind + "/" + ("syn-job/" if kind in ("event", "artifact", "action") else "") + key
    def items(name, id_key):
        return {name: [{id_key: key}] if available else []}
    facade = SimpleNamespace(get_job=lambda uid: {"job_id": uid}, get_attempt=lambda uid: {"attempt_id": uid},
                              get_artifact_bindings=lambda job: items("artifacts", "artifact_id"),
                              get_job_events=lambda job, after_sequence: items("events", "event_id"),
                              list_action_requests=lambda job: items("action_requests", "action_request_id"))
    control = ControlStore(tmp_path / "control")
    control.load()
    initial = control.path.read_bytes()
    lookups = []
    def get_message(uid):
        lookups.append(uid)
        return SimpleNamespace(target_locator=locator)
    controller = MessagesProductController.__new__(MessagesProductController)
    controller.notifications = NotificationPlanner(SimpleNamespace(get=get_message), SyntheticWindowsBridge())
    controller.navigator = MessageNavigator(StableLocatorResolver(facade), control)
    api = NotificationsMixin()
    api._messages = controller
    calls = []
    api._window = SimpleNamespace(evaluate_js=calls.append)
    api._bring_main_window_to_foreground = lambda: calls.append("foreground")
    prefs = default_settings()["preferences"]
    prefs.update(notification_open_task=open_target, do_not_disturb_start="00:00", do_not_disturb_end="00:00")
    message = "syn-message" if by_message else None
    plan = plan_windows_notification(prefs, kind="COMPLETE", now=datetime(2025, 1, 1, 12), locator=locator,
                                     source_message_id=message)
    request = {"source_message_id": plan["source_message_id"]}
    if not legacy:
        request["activation_locator"] = plan["activation_locator"]
    receipt = api.activate_notification(request)
    assert (receipt["route"], calls) == (route, ["foreground", "window.Memorive?.app?.activate(" + json.dumps(route) + ")"])
    assert lookups == ([message] if by_message and (open_target or legacy) else [])
    if open_target and available:
        state = control.load()["state"]
        assert (state["route"], state["selected_locator"]) == (route, locator)
    else:
        assert control.path.read_bytes() == initial
        if open_target:
            assert receipt["navigation"]["status"] == "TARGET_UNAVAILABLE"
        else:
            assert receipt["navigation"] is None
