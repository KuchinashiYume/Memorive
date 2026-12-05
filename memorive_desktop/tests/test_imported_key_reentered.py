"""An imported settings file can point a config's key at a place outside Memorive's own (a hand-edited file).
Entering the key again with "Edit" stores it under Memorive's reference, and the configs follow it
(desktop/settings/controller.py, credential_replace)."""
import pytest

from memorive.desktop.settings.controller import SettingsController
from memorive.desktop.settings.credentials import CredentialReferenceManager, SyntheticDiscardCredentialBackend
from memorive.desktop.settings.store import SettingsStore

IMPORTED = "REF:windows:ImportedApp/DeepSeek/primary"
OWN = "REF:windows:Memorive/DeepSeek/primary"


def service(config_id, model, ref):
    return {"config_id": config_id, "provider": "DeepSeek", "credential_ref": ref, "plan": "STANDARD",
            "thinking": False, "model_name": model, "tier": "standard", "connection_status": "AVAILABLE"}


@pytest.mark.parametrize("own_row_exists", [False, True])
def test_the_key_entered_again_reaches_every_config_of_the_imported_reference(tmp_path, own_row_exists):
    controller = object.__new__(SettingsController)
    backend = SyntheticDiscardCredentialBackend()
    controller.credentials = CredentialReferenceManager(backend=backend)
    controller.store = SettingsStore(tmp_path / "profile")
    revision = 0
    if own_row_exists:
        revision = controller.credential_create(provider="DeepSeek", logical_key="primary",
                                                secret_input="synthetic-first", expected_revision=0)["settings_revision"]
    settings = controller.store.load()["settings"]
    settings["credential_references"].append({"credential_ref": IMPORTED, "provider": "DeepSeek",
        "logical_key": "primary", "status": "MISSING", "created_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-01-01T00:00:00Z"})
    settings["model_services"] += [service("ds-flash", "deepseek-v4-flash", IMPORTED),
                                   service("ds-pro", "deepseek-v4-pro", OWN if own_row_exists else IMPORTED)]
    revision = controller.store.save(settings, expected_revision=revision)["revision"]

    receipt = controller.credential_replace(credential_ref=IMPORTED, secret_input="synthetic",
                                            expected_revision=revision)

    settings = controller.store.load()["settings"]
    assert receipt["credential_ref"] == OWN
    assert [row["credential_ref"] for row in settings["credential_references"]] == [OWN]
    assert {(row["credential_ref"], row["connection_status"]) for row in settings["model_services"]} == {
        (OWN, "UNVERIFIED")}
    assert receipt["invalidated_model_service_count"] == 2
    assert controller.credentials.status(OWN)["status"] == "STORED_UNVERIFIED"
    assert not backend.has("ImportedApp/DeepSeek/primary")
    assert backend.delete_count == 0
