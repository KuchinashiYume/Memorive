"""Saved task node positions must be usable by the current-task page and the runner."""
import json
import pytest
from memorive.desktop.current_task.refinement_tasks import (
    REFINEMENT_NODE_IDS, RefinementTaskError, SessionRefinementTaskStore,
)


@pytest.mark.parametrize("position,extra", [(0, None), (2, 17), (4, "old"), (4, {})])
def test_reopen_reports_the_invalid_node_before_publication(tmp_path, position, extra):
    store = SessionRefinementTaskStore(tmp_path)
    task = store.create_task(display_name="sample", local_projection_id="session",
                             selected_profile_ref="fake", source_snapshot_sha256="A" * 64,
                             message_count=2)
    state = json.loads(store.state_path.read_bytes())
    nodes = state["tasks"][task["job_id"]]["nodes"]
    nodes.insert(position, extra)
    raw = json.dumps(state).encode()
    store.state_path.write_bytes(raw)

    for read in (lambda: SessionRefinementTaskStore(tmp_path), lambda: store.project(task["job_id"])):
        with pytest.raises(RefinementTaskError, match="^REFINEMENT_TASK_NODES_INVALID$"):
            read()
    assert store.state_path.read_bytes() == raw


def test_existing_four_node_task_can_reopen_and_start(tmp_path):
    store = SessionRefinementTaskStore(tmp_path)
    task = store.create_task(display_name="sample", local_projection_id="session",
                             selected_profile_ref="fake", source_snapshot_sha256="A" * 64,
                             message_count=2)
    reopened = SessionRefinementTaskStore(tmp_path)
    assert reopened.get_job(task["job_id"]) == task
    assert reopened.begin_step(task["job_id"], REFINEMENT_NODE_IDS[0])["nodes"][0]["state"] == "RUNNING"
