import pytest

from memorive.desktop.settings.controller import SettingsController
from memorive.desktop.settings.credentials import CredentialReferenceManager, SyntheticDiscardCredentialBackend
from memorive.desktop.settings.store import SettingsStore


@pytest.mark.parametrize("case", ["stale", "current", "missing"])
def test_revision_checked_before_replacing_a_stored_value(tmp_path, case):
    controller = object.__new__(SettingsController)
    backend = SyntheticDiscardCredentialBackend()
    controller.credentials = CredentialReferenceManager(backend=backend)
    controller.store = SettingsStore(tmp_path / "profile")
    created = controller.credential_create(provider="Fixture", logical_key="local",
        secret_input="synthetic-original", expected_revision=0)
    ref = created["credential_ref"]
    settings = controller.store.load()["settings"]
    settings["model_services"].append({
        "config_id": "model", "provider": "Fixture", "credential_ref": ref,
        "plan": "STANDARD", "thinking": False, "tier": "default",
        "model_name": "example", "connection_status": "AVAILABLE",
    })
    latest = controller.store.save(settings, expected_revision=created["settings_revision"])
    raw = controller.store.path.read_bytes()
    if case == "current":
        receipt = controller.credential_replace(credential_ref=ref,
            secret_input="synthetic-next", expected_revision=latest["revision"])
        assert receipt["settings_revision"] == 3
        assert receipt["invalidated_model_service_count"] == 1
        assert controller.store.load()["settings"]["model_services"][0]["connection_status"] == "UNVERIFIED"
        assert backend.write_count == 2
    else:
        reason = "SETTINGS_REVISION_CONFLICT:1:2" if case == "stale" else "CREDENTIAL_REFERENCE_NOT_FOUND"
        with pytest.raises(ValueError) as error:
            controller.credential_replace(credential_ref=ref if case == "stale" else ref + "x",
                secret_input="synthetic-next", expected_revision=1)
        assert str(error.value) == reason
        assert controller.store.path.read_bytes() == raw
        assert backend.write_count == 1
    assert backend.delete_count == backend.read_count == 0
