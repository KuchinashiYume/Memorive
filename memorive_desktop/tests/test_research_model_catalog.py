"""Which model profiles research can choose (memorive/research/reports/models.py).

profile_options() decides it from data: the saved settings and the recognized local models. The
desktop's catalog() and the window-less binding (memorive/research/workspace/headless_models.py) only
supply that data. Here the settings snapshot is replaced by a fixed list of profiles.
"""
from __future__ import annotations

import pytest

from memorive.research.reports import models as report_models


def profile(ref, kind, capability="CHAT", status="AVAILABLE", credential=True, runnable=None, exact=None):
    service = {"adapter_id": kind.lower() + "_adapter"}
    if runnable is not None:
        service["execution_eligible"] = runnable
    if exact is not None:
        service["exact_identity_available"] = exact
    return {"profile_ref": ref, "model": ref + " model", "profile_kind": kind, "capability": capability,
            "connection_status": status, "credential_reference_stored": credential,
            "execution_profile": {"model": {"model_name": ref + "-name"}, "service": service}}


PROFILES = [
    profile("api:ok", "API"),
    profile("api:offline", "API", status="UNAVAILABLE"),
    profile("api:no-key", "API", credential=False),
    profile("local:ok", "LOCAL", runnable=True, exact=True),
    profile("local:unverified", "LOCAL", runnable=True, exact=False),
    profile("cli:ok", "CLI"),
    profile("api:embed", "API", capability="EMBEDDING"),
]


@pytest.fixture
def snapshot(monkeypatch):
    import memorive.desktop.current_task.workflow_mapping as mapping
    given = {}

    def build(settings, *, settings_revision, local_model_profiles):
        given.update(settings=settings, revision=settings_revision, local=local_model_profiles)
        return {"profile_catalog": PROFILES}

    monkeypatch.setattr(mapping, "build_core_execution_snapshot", build)
    return given


def test_a_profile_is_eligible_when_connected_with_a_key_and_a_local_one_when_verified(snapshot):
    options = report_models.profile_options({"settings": {"theme": "x"}, "revision": 4}, [{"profile_ref": "local:ok"}])
    assert [(o["profile_ref"], o["eligible"]) for o in options] == [
        ("api:ok", True), ("api:offline", False), ("api:no-key", False),
        ("local:ok", True), ("local:unverified", False), ("cli:ok", True)]
    assert snapshot == {"settings": {"theme": "x"}, "revision": 4, "local": [{"profile_ref": "local:ok"}]}
    assert options[0] == {"profile_ref": "api:ok", "model": "api:ok model", "profile_kind": "API", "model_name": "api:ok-name",
                          "display_name": "api:ok model", "binding_hash": report_models.sha(PROFILES[0]["execution_profile"]),
                          "adapter_id": "api_adapter", "eligible": True}


def test_each_capability_has_its_own_list(snapshot):
    options = report_models.profile_options({"settings": {}, "revision": 0}, [], "EMBEDDING")
    assert [o["profile_ref"] for o in options] == ["api:embed"]


@pytest.mark.parametrize("node, profiles, found", [
    ("api:bge", {}, "api:bge"), ("local:bge", {}, "local:bge"), (None, {}, None), ("api:other", {}, None), ("missing", {}, None),
    ("api:bge", {"status": "UNAVAILABLE"}, None), ("api:bge", {"credential": False}, None)])
def test_the_vector_model_of_step_02_is_the_one_its_node_names_when_it_can_be_used(monkeypatch, node, profiles, found):
    import memorive.desktop.current_task.workflow_mapping as mapping

    def named(ref, kind, model, **more):
        row = profile(ref, kind, capability="EMBEDDING", **more)
        row["execution_profile"]["model"]["model_name"] = model
        return row
    catalog = [named("api:bge", "API", "BAAI/bge-m3", **profiles), named("api:other", "API", "text-embedding-3-small"),
               named("local:bge", "LOCAL", "bge-m3:latest", runnable=True, exact=True), profile("api:ok", "API")]
    monkeypatch.setattr(mapping, "build_core_execution_snapshot", lambda settings, **more: {
        "profile_catalog": catalog, "workflow_config": {"nodes": {"02_CHUNK_EMBEDDING": {"profile_ref": node}}}})

    class Service:
        def call(self, method, params):
            assert method == "settings.get_state"
            return {"settings": {}, "revision": 1}
    option = report_models.processing_embedding(Service(), None)
    assert (option and option["profile_ref"]) == found


def test_the_vectors_of_step_02_are_looked_for_where_the_workflow_keeps_them(tmp_path, monkeypatch):
    import os
    from memorive.documents.processing import chunk_vectors
    from memorive.documents.workflow.executor import CorePipelineExecutor
    from memorive.documents.processing import config
    before = dict(os.environ)
    roots = {name: getattr(config, name) for name in ("VAULT_ROOT", "OPS_ROOT", "SANDBOX_ROOT", "CHROMA_ROOT")}
    try:
        CorePipelineExecutor(validation_runner=None, runtime_root=tmp_path / "runtime")
        assert chunk_vectors.file_for("sandbox") == chunk_vectors.file_in((tmp_path / "runtime").resolve())
    finally:
        os.environ.clear()
        os.environ.update(before)
        for name, value in roots.items():
            setattr(config, name, value)
