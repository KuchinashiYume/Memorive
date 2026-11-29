"""The bridge already delivered the toast when writing its projection failed."""
import pytest

from memorive.desktop.messages.contracts import canonical_sha256
from memorive.desktop.messages.notifications import NotificationPlanner, NotificationPreferences, SyntheticWindowsBridge
from memorive.desktop.messages.product_controller import _SEED_ROWS, _event
from memorive.desktop.messages.projection import MessageProjectionEngine
from memorive.desktop.messages.store import MessageStore


def test_retried_delivery_reports_suppression_and_closes_the_persisted_state(tmp_path, monkeypatch):
    store = MessageStore(tmp_path)
    event = _event(1, _SEED_ROWS[0])
    event["severity"] = "RED"
    MessageProjectionEngine(store, synthetic_only=True).ingest([event])
    message, = store.records()
    bridge = SyntheticWindowsBridge()
    delivery = NotificationPlanner(store, bridge)

    def failed(*args, **kwargs):
        raise OSError("synthetic interrupted projection write")

    with monkeypatch.context() as hold:
        hold.setattr(store, "update_record", failed)
        with pytest.raises(OSError, match="synthetic interrupted"):
            delivery.deliver(message.message_id)
    assert list(bridge.sent) == [message.message_id]
    assert store.get(message.message_id).notification_state != "TOAST_SENT"

    retry = delivery.deliver(message.message_id)
    assert retry["notification_state"] == "TOAST_SENT"
    assert retry["toast_emitted"] is False
    assert retry["toast_receipt_sha256"] == canonical_sha256(bridge.emit(message))
    assert store.get(message.message_id).notification_state == "TOAST_SENT"
    again = delivery.deliver(message.message_id)
    assert (again["status"], again["toast_emitted"]) == ("DUPLICATE_SUPPRESSED", False)
    assert bridge.os_api_calls == bridge.registration_calls == 0


@pytest.mark.parametrize(("preferences", "severity", "state", "emitted"), [
    ({}, "RED", "TOAST_SENT", True),
    ({}, "BLUE", "IN_APP_ONLY", False),
    ({"enabled": False}, "YELLOW", "BLOCKED_DISABLED", False),
    ({"quiet_mode": True}, "RED", "BLOCKED_QUIET", False),
    ({"capability_status": "BLOCKED", "blocked_reason": "offline"}, "RED", "BLOCKED_UNAVAILABLE", False),
])
def test_delivery_reports_only_an_actual_emission(tmp_path, preferences, severity, state, emitted):
    store = MessageStore(tmp_path)
    event = _event(1, _SEED_ROWS[0])
    event["severity"] = severity
    MessageProjectionEngine(store, synthetic_only=True).ingest([event])
    message, = store.records()
    bridge = SyntheticWindowsBridge()
    planner = NotificationPlanner(store, bridge, preferences=NotificationPreferences(**preferences))
    receipt = planner.deliver(message.message_id)
    assert receipt["toast_emitted"] is emitted
    assert receipt["notification_state"] == state == store.get(message.message_id).notification_state
    assert list(bridge.sent) == ([message.message_id] if emitted else [])
    assert (receipt["toast_receipt_sha256"] is not None) is emitted
    assert receipt["blocked_reason"] == preferences.get("blocked_reason")
