"""The product's hard RED/YELLOW protection applies when an existing message escalates."""
import pytest
from memorive.desktop.messages.controller import MessageController
from memorive.desktop.messages.product_controller import _event, _SEED_ROWS
from memorive.desktop.messages.projection import MessageProjectionEngine
from memorive.desktop.messages.store import MessageStore


@pytest.mark.parametrize("severity,protected", [("YELLOW",True),("RED",True),("GREEN",False)])
def test_bulk_actions_respect_updated_severity(tmp_path, severity, protected):
    store = MessageStore(tmp_path)
    engine = MessageProjectionEngine(store)
    actions = MessageController(store)
    first = _event(1, _SEED_ROWS[3])
    created = engine.ingest([first])
    mid = created["actions"][0]["message_id"]
    later = dict(first, sequence=2, event_id="syn-later", severity=severity,
                 target_locator="memorive://job/syn-job-001")
    updated = engine.ingest([later])
    assert updated["message_updated_count"] == 1
    all_read = actions.mark_all_read()
    assert (mid in all_read["protected"]) is protected
    bulk = actions.bulk_apply([mid], "CONFIRM")
    assert (mid in bulk["skipped"]) is protected
    row = store.get(mid)
    assert row.occurrence_count == 2
    assert (row.read_state == "UNREAD") is protected
