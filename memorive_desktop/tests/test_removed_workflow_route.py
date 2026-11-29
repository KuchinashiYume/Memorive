from types import SimpleNamespace

import pytest

from memorive.desktop.settings.contracts import DEFAULT_PROFILE_BY_NODE
from memorive.desktop.settings.controller import SettingsController
from memorive.desktop.settings.store import SettingsStore


def setup_routes(tmp_path):
    store = SettingsStore(tmp_path / "profile")
    settings = store.load()["settings"]
    for logical in ("first", "second"):
        ref = f"REF:windows:Memorive/relay/{logical}"
        settings["credential_references"].append({
            "credential_ref": ref, "provider": "Relay", "logical_key": logical,
            "status": "STORED_UNVERIFIED", "created_at": "2026-01-01T00:00:00Z",
            "updated_at": "2026-01-01T00:00:00Z",
        })
        settings["model_services"].append({
            "config_id": logical, "provider": "Relay", "credential_ref": ref,
            "plan": "STANDARD", "thinking": False, "tier": "default", "model_name": logical,
            "connection_status": "AVAILABLE",
        })
    nodes = {row["node_id"]: row for row in settings["workflow"]["nodes"]}
    nodes["analysis"].update(profile_ref="first", test_score=87)
    nodes["card_distill"].update(profile_ref="second", test_score=63)
    removed = []
    controller = object.__new__(SettingsController)
    controller.store = store
    controller.credentials = SimpleNamespace(delete=lambda ref: removed.append(ref) or {})
    return controller, settings, nodes, removed


@pytest.mark.parametrize("entry", ["credential", "service"])
def test_removing_scored_route_clears_only_its_mapped_score(tmp_path, entry):
    controller, settings, _, removed = setup_routes(tmp_path)
    saved = controller.store.save(settings, expected_revision=0)
    ref = settings["model_services"][0]["credential_ref"]
    if entry == "credential":
        receipt = controller.credential_delete(credential_ref=ref, expected_revision=saved["revision"])
    else:
        receipt = controller.model_service_remove(config_id="first", expected_revision=saved["revision"])
    after = controller.store.load(recover_corruption=False)
    nodes = {row["node_id"]: row for row in after["settings"]["workflow"]["nodes"]}
    assert after["revision"] == receipt["settings_revision"] == 2
    assert removed == [ref]
    assert [(n["profile_ref"], n["test_score"]) for n in (nodes["analysis"], nodes["card_distill"])] == [
        (DEFAULT_PROFILE_BY_NODE["analysis"], None), ("second", 63)]


@pytest.mark.parametrize("entry", ["credential", "service"])
@pytest.mark.parametrize("fallback", ["first", "second", None])
def test_removing_route_releases_only_its_ingest_fallback(tmp_path, entry, fallback):
    controller, settings, nodes, removed = setup_routes(tmp_path)
    nodes["ingest"]["fallback_profile_ref"] = fallback
    saved = controller.store.save(settings, expected_revision=0)
    ref = settings["model_services"][0]["credential_ref"]
    if entry == "credential":
        receipt = controller.credential_delete(credential_ref=ref, expected_revision=saved["revision"])
    else:
        receipt = controller.model_service_remove(config_id="first", expected_revision=saved["revision"])
    after = controller.store.load(recover_corruption=False)
    ingest = next(n for n in after["settings"]["workflow"]["nodes"] if n["node_id"] == "ingest")
    assert ingest["fallback_profile_ref"] == (None if fallback == "first" else fallback)
    assert ingest["profile_ref"] == DEFAULT_PROFILE_BY_NODE["ingest"]
    assert [r["config_id"] for r in after["settings"]["model_services"]] == ["second"]
    assert removed == [ref]
    assert receipt["settings_revision"] == after["revision"] == 2
