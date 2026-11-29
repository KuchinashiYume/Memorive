from pathlib import Path

import pytest

from memorive.desktop.work_log.product_controller import WorkLogProductController, WorkLogProductError


def open_log(root):
    return WorkLogProductController(None, None, root, root, root, include_synthetic_projection=False)


@pytest.mark.parametrize("bad,code", [
    ({"page_size": 0}, "WORK_LOG_PAGING_INVALID"), ({"severity": "invalid"}, "WORK_LOG_SEVERITY_AXIS_INVALID"),
    ({"date_from": "yesterday"}, "WORK_LOG_DATE_FROM_INVALID"), ({"date_to": "tomorrow"}, "WORK_LOG_DATE_TO_INVALID"),
    ({"page": "invalid"}, "invalid literal"), ({"time_range": "invalid"}, "WORK_LOG_FILTER_AXIS_INVALID"),
    ({"ledger_type": "invalid"}, "WORK_LOG_FILTER_AXIS_INVALID"), ({"unrecognized": 1}, "WORK_LOG_PRODUCT_PARAMS_INVALID")])
def test_rejected_filter_keeps_prior_page_and_revision(bad, code, tmp_path):
    c = open_log(tmp_path)
    c.call("work_log.set_filter", {"page": 2, "time_range": "all"})
    before = c.state_path.read_bytes()
    previous = c.call("work_log.list_entries", {})
    with pytest.raises(ValueError, match=code):
        c.call("work_log.set_filter", bad)
    assert c.state_path.read_bytes() == before, "invalid filter persisted"
    assert open_log(tmp_path).call("work_log.list_entries", {}) == previous


def test_repaired_legacy_filter_updates_one_revision(tmp_path):
    import json
    c = open_log(tmp_path)
    old = c._load()
    old["severity"] = "invalid"
    c.state_path.write_text(json.dumps(old), encoding="utf8")
    receipt = c.call("work_log.set_filter", {"severity": "INFO"})
    listing = open_log(tmp_path).call("work_log.list_entries", {})
    assert receipt["view_snapshot_id"] == listing["view_snapshot_id"]
    assert receipt["revision"] == old["revision"] + 1 and listing["severity"] == "INFO"
