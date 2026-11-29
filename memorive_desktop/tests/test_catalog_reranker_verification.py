from collections import Counter
import json
from types import SimpleNamespace

import pytest

from memorive.desktop.settings.controller import SettingsController
from memorive.desktop.settings.store import SettingsStore
from memorive.models.validation.runner import LiveModelValidationRunner
from memorive.models.validation.transport import HttpResponse


@pytest.mark.parametrize("name,listed,expected,capability", [
    ("bge-reranker-v2", True, "AVAILABLE", "RERANKER"),
    ("bge-reranker-v2", False, "INVALID", "RERANKER"),
    ("plain-chat", True, "AVAILABLE", "CHAT"),
])
def test_model_catalog_status_and_receipt_agree(tmp_path, name, listed, expected, capability):
    calls = []
    def request(**kwargs):
        calls.append(kwargs["method"])
        items = [{"id": name if listed else "other-model"}]
        return HttpResponse(200, json.dumps({"data": items}).encode())

    controller = object.__new__(SettingsController)
    controller.store = SettingsStore(tmp_path / "profile")
    controller.metrics = Counter()
    controller.model_validation_runner = LiveModelValidationRunner(
        credential_resolver=lambda ref: b"synthetic", preferences_loader=lambda: {"proxy_mode": "NONE"},
        scratch_root=tmp_path / "runner", http_transport=SimpleNamespace(request=request),
        process_transport=SimpleNamespace(),
    )
    settings = controller.store.load()["settings"]
    ref = "REF:windows:Memorive/fixture/catalog"
    settings["credential_references"] = [{
        "credential_ref": ref, "provider": "fixture", "logical_key": "catalog",
        "status": "STORED_UNVERIFIED", "created_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-01-01T00:00:00Z",
    }]
    settings["model_services"] = [{
        "config_id": "catalog", "provider": "Qwen", "credential_ref": ref,
        "model_name": name, "plan": "STANDARD", "thinking": False, "tier": "default",
        "connection_status": "UNVERIFIED",
    }]
    controller.store.save(settings, expected_revision=0)
    try:
        receipt = controller.verify_api_model(config_id="catalog")
    finally:
        assert calls == ["GET"]
        saved = controller.store.load()
        assert saved["settings"]["model_services"][0]["connection_status"] == expected
    assert receipt["status"] == receipt["connection_status"] == expected
    assert receipt["revision"] == saved["revision"]
    assert receipt["model_capability"] == capability
    assert receipt["external_model_calls"] == 0


def test_unknown_model_capability_still_rejected():
    controller = object.__new__(SettingsController)
    with pytest.raises(ValueError, match="^MODEL_VALIDATION_CAPABILITY_INVALID$"):
        controller._validation_receipt(kind="API", target_ref="catalog",
            envelope={"revision": 1, "settings_sha256": "a" * 64},
            result={"status": "AVAILABLE", "model_capability": "made-up"}, persistent_mutation=False)
