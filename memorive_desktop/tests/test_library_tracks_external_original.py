from pathlib import Path

import pytest

from memorive.documents.library import LibraryProductController
from memorive.documents.storage import external
from tests.test_library_listing import Desk, PAPER, sha


@pytest.mark.parametrize("scenario", ["already_moved", "move_after_list", "change_after_list", "missing_after_list", "stable", "restore"])
def test_library_tracks_the_current_original_without_changing_the_job(tmp_path, monkeypatch, scenario):
    desk = Desk(tmp_path)
    desk.job["artifact_bindings"] = [r for r in desk.job["artifact_bindings"] if r["artifact_id"] != "core-source-document"]
    original = tmp_path/"original.pdf"
    moved = tmp_path/"renamed.pdf"
    original.write_bytes(PAPER)
    held = {"held_by": "zotero", "path": str(original), "sha256": sha(PAPER), "bytes": len(PAPER)}
    desk.job["snapshots"]["resolved_task_input"]["content"]["held_elsewhere"] = held
    monkeypatch.setitem(external._LOCATORS, "zotero", lambda record: moved)
    if scenario == "already_moved":
        original.rename(moved)
    if scenario == "restore":
        original.unlink()
    first = desk.shown()["core-card"]
    if scenario == "move_after_list":
        original.rename(moved)
    elif scenario == "change_after_list":
        original.write_bytes(PAPER + b" revised")
    elif scenario == "missing_after_list":
        original.unlink()
    elif scenario == "restore":
        assert first["source_state"] == "missing"
        original.write_bytes(PAPER)
    desk.calls.clear()
    card = desk.shown()["core-card"]
    assert desk.calls == ["list_jobs"]
    state = {"change_after_list": "changed", "missing_after_list": "missing"}.get(scenario, "present")
    path = moved if scenario in {"already_moved","move_after_list"} else original
    assert (card["source_state"], card["source_file_exists"], Path(card["source_private_path"])) == (
        state, state == "present", path), "library original no longer matches its external location"
    if state == "present":
        file, content = LibraryProductController.read_core_entry_file(card, root_field="source_root",
            path_field="source_private_path", sha256_field="source_content_sha256", error_scope="SOURCE")
        assert file == path and content == PAPER
    assert Path(card["private_path"]).read_bytes() == b"# Card"
