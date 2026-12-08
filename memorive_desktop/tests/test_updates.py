"""The weekly default of the external sources and the import of cached exam scores; no inference."""
from copy import deepcopy
from types import SimpleNamespace
from memorive.desktop.settings.external_sources import default_sources
from memorive.desktop.settings.contracts import default_settings
from memorive.desktop.settings.controller import SettingsController
from memorive.desktop.settings.store import SettingsStore


def test_weekly_defaults_and_state():
    assert all(row["refresh_mode"] == "WEEKLY" for row in default_sources())

def test_existing_scores_import_is_idempotent_and_preserves_all_other_settings(tmp_path):
    store = SettingsStore(tmp_path, default_factory=lambda:default_settings(workspace_root=str(tmp_path/'workspace'), artifact_root=str(tmp_path/'artifacts')))
    state = store.load()
    next(n for n in state["settings"]["workflow"]["nodes"] if n["node_id"] == "card_distill")["test_score"] = 59
    store.save(state["settings"], expected_revision=state["revision"])
    class Runner:
        def cached_workflow_node_score(self, node, target):
            return {"score":90} if node["node_id"] == "card_distill" else None
    controller = SettingsController(store=store, credentials=SimpleNamespace(), capabilities=SimpleNamespace(snapshot=lambda:{}), directory_policy=SimpleNamespace(), workflow_exams=Runner())
    before = store.load()
    result = controller.import_cached_exam_scores()
    after = store.load()
    assert result["status"] == "IMPORTED"
    expected = deepcopy(before["settings"])
    next(n for n in expected["workflow"]["nodes"] if n["node_id"] == "card_distill")["test_score"] = 90
    assert after["settings"] == expected
    assert controller.import_cached_exam_scores()["status"] == "UNCHANGED"
    assert store.load()["revision"] == after["revision"]
    assert list((tmp_path/'exam_score_imports').glob('*.json'))

