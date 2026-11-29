"""A failed dismissal write leaves the failed task available for the same user's retry."""
import json
from pathlib import Path

import pytest
from memorive.desktop.current_task import product_controller
from test_failed_task_deleted import Desk


def test_existing_and_new_dismissals_survive_a_failed_write(tmp_path, monkeypatch):
    desk = Desk(tmp_path)
    first = desk.fail()
    desk.tasks.call("current_task.delete_failed", {"job_id": first})
    second = desk.fail()
    desk.tasks.call("current_task.select_task", {"run": second})
    path = tmp_path / "tasks" / "dismissed_failed_tasks.json"
    old = path.read_bytes()
    real_replace = product_controller.os.replace
    def reject(source, dest):
        if Path(dest) == path:
            raise OSError("synthetic dismissal write failure")
        return real_replace(source, dest)
    with monkeypatch.context() as patch:
        patch.setattr(product_controller.os, "replace", reject)
        with pytest.raises(OSError, match="synthetic dismissal write failure"):
            desk.tasks.call("current_task.delete_failed", {"job_id": second})
    assert path.read_bytes() == old
    visible = desk.tasks.call("current_task.list", {})["production_bindings"]
    assert [row["job_id"] for row in visible] == [second]
    assert desk.tasks.session.view()["job_id"] == second
    assert desk.item["state"] == "QUEUED"
    receipt = desk.tasks.call("current_task.delete_failed", {"job_id": second})
    assert receipt["status"] == "PASS"
    assert set(json.loads(path.read_bytes())["jobs"]) == {first, second}
    assert not desk.tasks.call("current_task.list", {})["production_bindings"]
