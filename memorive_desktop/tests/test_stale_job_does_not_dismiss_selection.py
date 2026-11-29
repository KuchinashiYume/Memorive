"""A stale task card cannot dismiss whichever failed job is selected now."""
import pytest

from memorive.desktop.service.client import RemoteCallError
from test_failed_task_deleted import desk


@pytest.mark.parametrize("key,requested", [("job_id","old-card"), ("job_id",""), ("job_id",17), ("run",17)])
def test_stale_explicit_target_keeps_the_selected_job(desk, key, requested, monkeypatch):
    selected = desk.fail()
    desk.tasks.session.select_task(selected)
    original = desk.tasks.adapter.call
    released = []
    def remote(method, params):
        if method == "get_job" and params["job_id"] == "old-card":
            raise RemoteCallError({"code": "JOB_NOT_FOUND"})
        if method == "inbox.release_failed":
            released.append(params["job_id"])
        return original(method, params)
    monkeypatch.setattr(desk.tasks.adapter, "call", remote)
    try:
        receipt = desk.tasks.call("current_task.delete_failed", {key: requested})
    except ValueError as error:
        assert str(error) == "CURRENT_TASK_JOB_REQUIRED"
    else:
        pytest.fail(f"stale card dismissed selected job={receipt['job_id']==selected}, "
                    f"released selected inbox item={released==[selected]}, new state={desk.item['state']}")
    assert not released
    assert desk.item["state"] == "ERROR" and desk.item["job_id"] == selected
    assert desk.tasks.session.view()["job_id"] == selected
    assert not desk.tasks._task_lifecycle_path.exists()


def test_omitting_the_target_still_uses_the_selection(desk):
    selected = desk.fail()
    desk.tasks.session.select_task(selected)
    receipt = desk.tasks.call("current_task.delete_failed", {})
    assert receipt["job_id"] == selected and receipt["removed_from_task_projection"]
    assert desk.item["state"] == "QUEUED"
