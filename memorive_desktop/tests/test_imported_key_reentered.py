"""An imported settings file can point a config's key at a place outside Memorive's own (a hand-edited file).
Entering the key again with "Edit" stores it under Memorive's reference, and the configs follow it
(desktop/settings/controller.py, credential_replace). The settings page saves a draft it read before the key
was entered; it moves that draft the same way (settings.js, movedCredentialRef)."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from memorive.desktop.settings.controller import SettingsController
from memorive.desktop.settings.credentials import CredentialReferenceManager, SyntheticDiscardCredentialBackend
from memorive.desktop.settings.store import SettingsStore

IMPORTED = "REF:windows:ImportedApp/DeepSeek/primary"
OWN = "REF:windows:Memorive/DeepSeek/primary"
SETTINGS_JS = Path(__file__).resolve().parents[1] / "ui" / "integrated" / "routes" / "settings" / "settings.js"


def service(config_id, model, ref, **extra):
    return {"config_id": config_id, "provider": "DeepSeek", "credential_ref": ref, "plan": "STANDARD",
            "thinking": False, "model_name": model, "tier": "standard", "connection_status": "AVAILABLE", **extra}


def imported(tmp_path, own_row_exists=False, **extra):
    """A controller whose settings hold the imported reference and two DeepSeek configs; returns it, its key
    backend and the settings revision."""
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
                                   service("ds-pro", "deepseek-v4-pro", OWN if own_row_exists else IMPORTED, **extra)]
    return controller, backend, controller.store.save(settings, expected_revision=revision)["revision"]


@pytest.mark.parametrize("own_row_exists", [False, True])
def test_the_key_entered_again_reaches_every_config_of_the_imported_reference(tmp_path, own_row_exists):
    controller, backend, revision = imported(tmp_path, own_row_exists)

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


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")
def test_the_settings_page_moves_its_draft_as_the_saved_configs_were_moved(tmp_path):
    controller, _, revision = imported(tmp_path, api_header_refs={"x-extra-key": IMPORTED})
    draft = controller.store.load()["settings"]["model_services"]
    receipt = controller.credential_replace(credential_ref=IMPORTED, secret_input="synthetic",
                                            expected_revision=revision)
    saved = controller.store.load()["settings"]["model_services"]

    source = SETTINGS_JS.read_text(encoding="utf-8").replace("\r\n", "\n")
    function = re.search(r"\n  const movedCredentialRef = .*?\n  };\n", source, re.S).group(0)
    runner = tmp_path / "moved.js"
    runner.write_text(function + f"const services = {json.dumps(draft)};\n"
                      f"movedCredentialRef(services, {json.dumps(IMPORTED)}, {json.dumps(receipt['credential_ref'])});\n"
                      "console.log(JSON.stringify(services));\n", encoding="utf-8")
    out = subprocess.run([shutil.which("node"), str(runner)], capture_output=True, text=True, encoding="utf-8",
                         timeout=60)
    assert out.returncode == 0, out.stderr

    def refs(services):
        return [(row["config_id"], row["credential_ref"], row.get("api_header_refs")) for row in services]
    assert refs(json.loads(out.stdout)) == refs(saved)
    assert refs(saved) == [("ds-flash", OWN, None), ("ds-pro", OWN, {"x-extra-key": OWN})]
