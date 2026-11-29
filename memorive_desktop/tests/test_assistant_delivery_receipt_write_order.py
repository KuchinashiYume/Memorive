import threading

import pytest

from memorive.desktop.assistant.delivery import AssistantDeliveryQueue
from memorive.desktop.assistant.desktop import AssistantDesktop


@pytest.mark.parametrize("event,reduced,consumed", [
    ("COMPLETED", False, True), ("STATIC", True, True),
    ("STARTED", False, False), ("STATIC", False, False),
])
def test_queue_survives_receipt_write_failure(tmp_path, monkeypatch, event, reduced, consumed):
    assistant = AssistantDesktop.__new__(AssistantDesktop)
    assistant.lock = threading.RLock()
    assistant.delivery_session = "first"
    assistant.deliveries = AssistantDeliveryQueue(tmp_path / "queue.json")
    assistant.presentation_receipt_path = tmp_path / "receipt.json"
    key = {"locator": "memorive://message/example", "reason_code": "MESSAGE_UPDATE",
           "animation_state": "MESSAGE", "delivery_id": "message:example", "reduced_motion": reduced}
    assistant.deliveries.enqueue(key["delivery_id"], {"locator": key["locator"]})
    assert assistant.claim_presentation_delivery(key)["status"] == "CLAIMED"
    before_queue = assistant.deliveries.path.read_bytes()
    before_receipt = assistant.presentation_receipt_path.read_bytes()

    def fail_write(*args):
        raise OSError("synthetic disk full")

    request = {**key, "event": event, "deduplicated": False, "single_shot_started": event == "STARTED"}
    with monkeypatch.context() as patch:
        patch.setattr(assistant, "write_json_file", fail_write)
        with pytest.raises(OSError, match="synthetic disk full"):
            assistant.record_presentation_receipt(request)
    assert assistant.deliveries.path.read_bytes() == before_queue, "queue changed before durable receipt"
    assert assistant.presentation_receipt_path.read_bytes() == before_receipt
    assistant.delivery_session = "after-restart"
    assert assistant.claim_presentation_delivery(key)["status"] == "CLAIMED"
    assert assistant.record_presentation_receipt(request)["status"] == "PASS"
    assert (assistant.deliveries.peek() is None) is consumed


@pytest.mark.parametrize("event,reduced", [("STATIC", True), ("COMPLETED", False)])
def test_persisted_final_receipt_retries_ack_after_restart(tmp_path, monkeypatch, event, reduced):
    assistant = AssistantDesktop.__new__(AssistantDesktop)
    assistant.lock = threading.RLock()
    assistant.delivery_session = "first"
    assistant.deliveries = AssistantDeliveryQueue(tmp_path / "queue.json")
    assistant.presentation_receipt_path = tmp_path / "receipt.json"
    key = {"locator": "memorive://message/example", "reason_code": "MESSAGE_UPDATE",
           "animation_state": "MESSAGE", "delivery_id": "message:example", "reduced_motion": reduced}
    assistant.deliveries.enqueue(key["delivery_id"], {})
    assistant.claim_presentation_delivery(key)

    def fail_ack(_delivery_id):
        raise OSError("synthetic queue write failure")

    with monkeypatch.context() as patch:
        patch.setattr(assistant.deliveries, "ack", fail_ack)
        with pytest.raises(OSError, match="synthetic queue write failure"):
            assistant.record_presentation_receipt({**key, "event": event, "deduplicated": False,
                                                 "single_shot_started": False})
    assert assistant.deliveries.peek() is not None
    assistant.delivery_session = "after-restart"
    assert assistant.claim_presentation_delivery(key)["status"] == "ALREADY_CONSUMED"
    assert assistant.deliveries.peek() is None
