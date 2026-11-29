import json

import pytest

from memorive.desktop.settings.contracts import default_settings, validate_settings
from memorive.desktop.settings.store import SettingsStore


@pytest.mark.parametrize("value", [None, [], "old-text", 0])
def test_workflow_row_uses_declared_type_error_and_recovery_reason(tmp_path, value):
    store = SettingsStore(tmp_path)
    envelope = store.load()
    envelope["settings"]["workflow"]["nodes"][1] = value
    store.path.write_text(json.dumps(envelope), encoding="utf8")
    raw = store.path.read_bytes()
    recovered = store.load()
    receipt = json.loads(store.recovery_receipt_path.read_bytes())
    assert receipt["reason_code"] == "WORKFLOW_NODE_TYPE_INVALID", "workflow row diagnostic"
    assert (tmp_path / receipt["quarantine_name"]).read_bytes() == raw
    assert recovered["settings"] == validate_settings(default_settings())
    with pytest.raises(ValueError, match="^WORKFLOW_NODE_TYPE_INVALID$"):
        validate_settings(envelope["settings"])


@pytest.mark.parametrize("mode", ["valid", "reordered", "missing_id", "not_list"])
def test_ordinary_workflow_shape(mode):
    settings = default_settings()
    nodes = settings["workflow"]["nodes"]
    if mode == "valid":
        assert validate_settings(settings)["workflow"]["nodes"] == nodes
        return
    if mode == "reordered":
        nodes.reverse()
    elif mode == "missing_id":
        del nodes[1]["node_id"]
    else:
        settings["workflow"]["nodes"] = {}
    with pytest.raises(ValueError, match="^WORKFLOW_NODE_DENOMINATOR_DRIFT$"):
        validate_settings(settings)
