import pytest

from test_research_discovery_feedback import api


@pytest.mark.parametrize("bad,code", [
    ("research-no-such-task", "RESEARCH_TASK_NOT_FOUND"),
    ("no-such-document", "CURRENT_TASK_VISUAL_RUN_UNKNOWN"),
])
def test_failed_selection_preserves_the_open_research_view(api, monkeypatch, tmp_path, bad, code):
    run = "research-" + "1" * 24
    row = {"run_id": run, "kind": "discovery", "status": "QUEUED", "stage": "WAITING",
           "workflow_kind": "RESEARCH_DISCOVERY", "title": "Synthetic selection",
           "created_at": "2026-01-04T00:00:00Z", "history": False}
    monkeypatch.setattr(api._research, "task_list", lambda: {"rows": [row]})
    monkeypatch.setattr(api._research, "run_path", lambda run_id: tmp_path / run_id)
    selected = api.call("current_task.select_task", {"run": run})
    assert selected["projection"]["attempt_id"] == run
    with pytest.raises(ValueError) as error:
        api.call("current_task.select_task", {"run": bad})
    assert str(error.value) == code
    assert api.call("current_task.view", {}) == selected
    assert api.call("current_task.select_node", {"node_id": "ingest"}) == selected

    # The ordinary task controller still takes over after it accepts its next selection.
    calls = []
    def document(method, params):
        calls.append((method, params))
        return {"status": "PASS", "kind": "document"}
    monkeypatch.setattr(api._current_task, "call", document)
    assert api.call("current_task.select_task", {"run": "fixture-document"})["kind"] == "document"
    assert api.call("current_task.view", {})["kind"] == "document"
    assert calls == [("current_task.select_task", {"run": "fixture-document"}), ("current_task.view", {})]
