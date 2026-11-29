"""A restart handles an incomplete UTF-8 draft in either supported layout."""
from test_refinement_restart import _closed_while


def test_restart_with_unreadable_draft_bytes_uses_the_matching_old_file(tmp_path):
    job_id, after = _closed_while(tmp_path, steps_done=3, draft=True)
    current = after._refinement_draft_path("conversation-1", job_id)
    current.parent.mkdir()
    current.write_bytes(b'{"text":"\xe6\x97')
    assert after.end_interrupted_refinements()["ended_job_ids"] == [job_id]
    task = after._refinement_task_manager.get_session_refinement_task(job_id)
    assert (task["control_state"], task["model_calls"]) == ("SUCCEEDED", 1)
    assert after.completed == [("item-1", True, "")]
    assert [draft["task_id"] for draft in after.published] == [job_id]
    assert current.read_bytes() == b'{"text":"\xe6\x97'


def test_restart_with_unreadable_old_draft_ends_as_interrupted(tmp_path):
    job_id, after = _closed_while(tmp_path, steps_done=2)
    old = after._refinement_root / "conversation-1.json"
    old.write_bytes(b'{"text":"\xe6\x97')
    assert after.end_interrupted_refinements()["ended_job_ids"] == [job_id]
    task = after._refinement_task_manager.get_session_refinement_task(job_id)
    assert (task["control_state"], task["model_calls"]) == ("FAILED", 0)
    assert after.completed == [("item-1", False, "SESSION_REFINEMENT_INTERRUPTED")]
    assert after.published == []
    assert old.read_bytes() == b'{"text":"\xe6\x97'
