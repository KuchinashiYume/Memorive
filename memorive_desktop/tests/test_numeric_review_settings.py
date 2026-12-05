"""The choice of automatic numeric checks in the settings (settings v9, workflow.numeric_review) and what a new task
freezes of it (workflow_config.numeric_review_policy). A new profile and every earlier settings file check every
source up to the total, as before; a v8 file keeps the analysis switch the user set; a task keeps the policy it
was given when the settings change after it.
"""
from __future__ import annotations

import json
from copy import deepcopy

import pytest

from memorive.desktop.current_task.workflow_mapping import build_core_execution_snapshot
from memorive.desktop.settings.contracts import default_settings, settings_field_contract, validate_settings
from memorive.desktop.settings.store import SettingsStore
from memorive.documents.data_review.policy import AUTO_SOURCES, DEFAULT_CHOICE, frozen
from memorive.platform.json_files import canonical_sha256


def node(settings, node_id):
    return next(row for row in settings["workflow"]["nodes"] if row["node_id"] == node_id)


def v8_file(path, *, analysis):
    """A settings file as an earlier v2.10 build wrote it: no numeric review choice."""
    settings = default_settings()
    del settings["workflow"]["numeric_review"]
    settings["schema_version"] = "SettingsTemplate-v8"
    node(settings, "analysis")["enabled"] = analysis
    path.mkdir(parents=True, exist_ok=True)
    (path / "settings.json").write_text(json.dumps({
        "schema_version": "SettingsStoreEnvelope-v8", "revision": 4, "template_id": "settings-template-000004",
        "updated_at": "2026-12-05T00:00:00Z", "settings": settings, "settings_sha256": canonical_sha256(settings)}),
        encoding="utf-8")


def test_a_new_profile_checks_every_source_up_to_the_total_and_a_choice_is_checked_when_saved(tmp_path):
    store = SettingsStore(tmp_path / "settings")
    state = store.load()
    assert state["settings"]["workflow"]["numeric_review"] == DEFAULT_CHOICE
    chosen = deepcopy(state["settings"])
    chosen["workflow"]["numeric_review"] = {"auto_sources": ["explicit_sd_se", "p_domain"], "max_auto_checks": 30}
    saved = store.save(chosen, expected_revision=state["revision"])
    assert saved["settings"]["workflow"]["numeric_review"] == {"auto_sources": ["p_domain", "explicit_sd_se"],
                                                               "max_auto_checks": 30}
    chosen["workflow"]["numeric_review"]["max_auto_checks"] = 500
    with pytest.raises(ValueError, match="NUMERIC_REVIEW_LIMIT_INVALID"):
        validate_settings(chosen)
    contract = settings_field_contract()["numeric_review"]
    assert contract["auto_sources"] == list(AUTO_SOURCES) and contract["max_auto_checks"] == {"minimum": 1, "maximum": 200}


@pytest.mark.parametrize("analysis", [False, True])
def test_a_v8_file_gets_the_default_choice_and_keeps_the_analysis_switch_the_user_set(tmp_path, analysis):
    v8_file(tmp_path / "settings", analysis=analysis)
    state = SettingsStore(tmp_path / "settings").load()
    assert (state["schema_version"], state["revision"]) == ("SettingsStoreEnvelope-v9", 5)
    assert state["settings"]["workflow"]["numeric_review"] == DEFAULT_CHOICE
    assert node(state["settings"], "analysis")["enabled"] is analysis
    receipt = json.loads((tmp_path / "settings" / "settings_migration.json").read_text(encoding="utf-8"))
    assert (receipt["from_schema"], receipt["numeric_review_added"]) == ("SettingsTemplate-v8", True)


def test_an_exported_choice_comes_back_and_a_v8_export_is_taken_with_its_analysis_switch(tmp_path):
    from memorive.desktop.settings.capability import CapabilityProjection
    from memorive.desktop.settings.controller import SettingsController
    from memorive.desktop.settings.credentials import CredentialReferenceManager
    from memorive.desktop.settings.directory_policy import DirectoryPolicy
    for folder in ("workspace", "artifacts"):
        (tmp_path / folder).mkdir()
    store = SettingsStore(tmp_path / "settings", default_factory=lambda: default_settings(
        workspace_root=str(tmp_path / "workspace"), artifact_root=str(tmp_path / "artifacts")))
    controller = SettingsController(store=store, credentials=CredentialReferenceManager(),
                                    capabilities=CapabilityProjection([], revision="numeric-review"),
                                    directory_policy=DirectoryPolicy([tmp_path]))
    state = controller.store.load()
    chosen = deepcopy(state["settings"])
    chosen["workflow"]["numeric_review"] = {"auto_sources": [], "max_auto_checks": 1}
    revision = controller.store.save(chosen, expected_revision=state["revision"])["revision"]

    def export(settings):
        payload = {"schema_version": "SettingsRedactedExport-v1", "source_revision": 1, "settings": settings,
                   "credential_values_included": False}
        return dict(payload, export_sha256=canonical_sha256(payload))

    revision = controller.import_redacted(export(chosen), expected_revision=revision)["revision"]
    assert controller.store.load()["settings"]["workflow"]["numeric_review"] == {"auto_sources": [], "max_auto_checks": 1}
    old = deepcopy(chosen)
    del old["workflow"]["numeric_review"]
    old["schema_version"] = "SettingsTemplate-v8"
    node(old, "analysis")["enabled"] = False
    controller.import_redacted(export(old), expected_revision=revision)
    imported = controller.store.load()["settings"]
    assert imported["workflow"]["numeric_review"] == DEFAULT_CHOICE and node(imported, "analysis")["enabled"] is False


def test_a_task_freezes_the_choice_of_its_time_with_the_rule_versions():
    settings = default_settings()
    settings["workflow"]["numeric_review"] = {"auto_sources": ["printed_arithmetic"], "max_auto_checks": 9}
    snapshot = build_core_execution_snapshot(settings, settings_revision=3)
    kept = snapshot["workflow_config"]["numeric_review_policy"]
    assert kept == frozen({"auto_sources": ["printed_arithmetic"], "max_auto_checks": 9})
    assert kept["rule_version"] == "ExplicitNumericRules-v7" and kept["format_version"] == "LiteralNumericFormats-v6"
    # Settings changed afterwards: the task's snapshot is a copy and keeps what it was given.
    settings["workflow"]["numeric_review"]["auto_sources"] = list(AUTO_SOURCES)
    assert snapshot["workflow_config"]["numeric_review_policy"]["auto_sources"] == ["printed_arithmetic"]
    assert build_core_execution_snapshot(settings, settings_revision=4)["workflow_config"]["numeric_review_policy"][
        "auto_sources"] == list(AUTO_SOURCES)
