"""A legacy profile bound to a task is resolved without undoing settings saved for other tasks."""
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace

import pytest

from memorive.sessions.controller import SessionsProductController
from memorive.sessions.controller import refinement_tasks

ENDPOINT = "local-model-" + "a" * 20
MODEL = "sample-local-model"
CANONICAL = "local:" + "1" * 24
OTHER = "local:" + "2" * 24
LEGACY = "local-model:" + ENDPOINT + ":" + hashlib.sha256(MODEL.encode()).hexdigest()[:20]


def arrange(tmp_path, monkeypatch, saved):
    task = {"control_state": "QUEUED", "local_projection_id": "projection", "attempt_id": "attempt",
            "source_snapshot_sha256": "D" * 64, "selected_profile_ref": LEGACY}
    manager = SimpleNamespace(get_session_refinement_task=lambda key: task)
    ctrl = SessionsProductController(object(), object(), tmp_path / "contracts", tmp_path / "fixtures",
        tmp_path / "state", source_roots={"codex_home": tmp_path / "c", "claude_home": tmp_path / "d"},
        refinement_task_manager=manager)
    monkeypatch.setattr(ctrl, "_refinement_input", lambda key: ({}, [], {}, task["source_snapshot_sha256"]))
    options = [{"profile_ref": CANONICAL, "profile_kind": "LOCAL", "endpoint_id": ENDPOINT,
                "model_name": MODEL, "execution_eligible": True},
               {"profile_ref": OTHER, "profile_kind": "LOCAL", "execution_eligible": True}]
    monkeypatch.setattr(ctrl, "_configured_refinement_models", lambda: options)
    initial = {**ctrl._load_refinement_settings(), "profile_ref": saved, "include_tasks": True, "include_risks": True}
    ctrl._write_private_json(ctrl._refinement_settings_path, initial)

    def thread(*, kwargs, **unused):
        return SimpleNamespace(start=lambda: None)

    monkeypatch.setattr(refinement_tasks, "threading", SimpleNamespace(Thread=thread))
    return ctrl, options


@pytest.mark.parametrize("saved", [LEGACY, OTHER, ""])
def test_manual_start_resolves_old_binding_and_keeps_current_preference(tmp_path, monkeypatch, saved):
    ctrl, _ = arrange(tmp_path, monkeypatch, saved)
    before = ctrl._refinement_settings_path.read_bytes()
    writes = ctrl._metrics["local_projection_writes"]
    started = ctrl.call("sessions.refinement_start", {"job_id": "job"})
    assert started["selected_profile_ref"] == CANONICAL
    if saved == LEGACY:
        assert json.loads(ctrl._refinement_settings_path.read_bytes())["profile_ref"] == CANONICAL
        assert ctrl._metrics["local_projection_writes"] == writes + 1
    else:
        assert ctrl._refinement_settings_path.read_bytes() == before
        assert ctrl._metrics["local_projection_writes"] == writes


def test_queue_start_preserves_a_new_preference_saved_during_resolution(tmp_path, monkeypatch):
    ctrl, options = arrange(tmp_path, monkeypatch, LEGACY)
    started, proceed = Event(), Event()

    def pause_first_lookup():
        if not started.is_set():
            started.set()
            assert proceed.wait(10)
        return options

    monkeypatch.setattr(ctrl, "_configured_refinement_models", pause_first_lookup)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(ctrl._start_refinement_task, "job")
        try:
            assert started.wait(10)
            saved = ctrl.call("sessions.refinement_settings_save",
                {"profile_ref": OTHER, "include_risks": False, "include_tasks": False})["settings"]
        finally:
            proceed.set()
        assert pending.result(timeout=10)["selected_profile_ref"] == CANONICAL
    assert ctrl._load_refinement_settings() == saved
