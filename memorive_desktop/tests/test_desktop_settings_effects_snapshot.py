import json
from threading import RLock
from types import SimpleNamespace

import pytest

from memorive.desktop.api import ProductApi


@pytest.mark.parametrize("method,mode", [("settings.save", "replace"), ("settings.save_cli_services", "replace"),
                                        ("settings.save", "stable"), ("settings.save", "unchanged"),
                                        ("settings.save", "invalid"), ("settings.save_cli_services", "invalid")])
def test_refresh_applies_preferences_from_workflow_revision(tmp_path, method, mode):
    path = tmp_path / "state.json"
    def state(revision, language):
        return json.dumps({"revision": revision, "settings": {"preferences": {"language": language} if language else None}})
    path.write_text(state(9, None if mode == "invalid" else "zh-CN"), encoding="utf-8")
    reads, applied = [], []
    def call(op, params):
        if op == method:
            return {"persistent_mutation": mode != "unchanged"}
        assert op == "settings.get_state"
        row = json.loads(path.read_text(encoding="utf-8"))
        reads.append(row["revision"])
        if mode == "replace":
            path.write_text(state(10, "en-US"), encoding="utf-8")
        return row
    def workflow(row):
        return {"settings_revision": row["revision"], "settings_sha256": "a", "snapshot_sha256": "b",
                "configuration_ready": True, "embedding_status": "OFF", "external_route_activated": False}
    api = object.__new__(ProductApi)
    api._product_call_lock = RLock()
    api._service = SimpleNamespace(call=call)
    api._current_task = SimpleNamespace(update_workflow_settings=workflow)
    api._apply_runtime_preferences = lambda prefs: applied.append(prefs["language"]) or dict(prefs)
    if mode == "invalid" and method == "settings.save":
        with pytest.raises(RuntimeError, match="SETTINGS_PREFERENCES_UNAVAILABLE"):
            api.call(method, {})
        assert not applied
        return
    result = api.call(method, {})
    if mode == "unchanged":
        assert not reads and not applied and result == {"persistent_mutation": False}
    elif mode == "invalid":
        assert not applied and result["runtime_effects_status"] == "WARNING"
    else:
        assert result["core_workflow_mapping"]["settings_revision"] == 9
        assert result["core_workflow_mapping"]["embedding_status"] == "OFF"
        assert result["runtime_effects"]["language"] == "zh-CN" and applied == ["zh-CN"]
