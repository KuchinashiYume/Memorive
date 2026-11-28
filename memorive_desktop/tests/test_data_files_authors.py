"""Every line of the kinds kept in files has schema, at and by (DATA_FILES.md, "Line records"); a record memo writes
for its own part names memo with its version (memorive/platform/records/authors.py)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from memorive.platform.records.authors import VERSION, program
from memorive.research.workspace.file_kinds import data_files
from memorive.research.workspace.store import Store


@pytest.fixture
def store(tmp_path):
    root = tmp_path / "data" / "workspace" / "research_workspace"
    return Store(root, files=data_files(root))


def _lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _project_folder(store):
    return store.files.kinds["project"].known(store.files)["default"]


def test_the_version_in_by_is_the_programs_version():
    source_version = Path(__file__).resolve().parents[2] / "SOURCE_VERSION.json"
    if not source_version.is_file():
        pytest.skip("no SOURCE_VERSION.json next to this tree")
    assert json.loads(source_version.read_text(encoding="utf-8"))["version"] == VERSION
    assert program() == {"as": "program", "who": "memo", "version": VERSION}


def test_material_and_excerpt_lines_carry_the_common_fields(store):
    with store.tx() as db:
        store.put("artifact", "art_1", "default", {"project": "default", "title": "A", "kind": "library",
                                                   "state": "active"}, db=db)
        db.execute("INSERT INTO chunks VALUES('ev_1','art_1','default','text',1,1,NULL,'h')")
    folder = _project_folder(store)
    (line,) = _lines(folder / "materials.jsonl")
    assert line["schema"] == 1 and line["by"] == program() and line["at"] == line["updated"]
    head, excerpt = _lines(folder / "materials" / "art_1.jsonl")
    assert excerpt["schema"] == 1 and excerpt["kind"] == "excerpt"
    assert head["kind"] == "excerpts" and head["schema"] == 1 and head["by"] == program() and head["set"] == line["excerpts"]


def test_row_lines_carry_the_common_fields(store):
    store.put("research_topic", "default", "default", {"entries": []})
    (line,) = _lines(_project_folder(store) / "records" / "research_topic.jsonl")
    assert line["schema"] == 1 and line["by"] == program() and line["at"] == line["updated"]


def test_conversation_lines_name_who_wrote_each(store):
    messages = [{"id": "msg_1", "role": "user", "text": "How many?", "created_at": "2026-11-28T10:00:00+00:00"},
                {"id": "msg_2", "role": "assistant", "text": "Three.", "created_at": "2026-11-28T10:00:05+00:00"}]
    store.put("thread", "thread_1", "default", {"project": "default", "title": "Count", "temporary": False,
                                                "created_at": "2026-11-28T10:00:00+00:00", "messages": messages})
    (path,) = sorted(_project_folder(store).rglob("messages.jsonl"))
    by_id = {line["id"]: line for line in _lines(path)}
    assert by_id["msg_1"]["by"] == {"as": "user", "who": "user"} and by_id["msg_1"]["at"] == messages[0]["created_at"]
    assert by_id["msg_2"]["by"] == program()
    assert by_id["thread_1"]["by"] == program() and by_id["thread_1"]["at"] == by_id["thread_1"]["updated"]
    assert all(line["schema"] == 1 for line in by_id.values())
    store.put("answer_review", "review_1", "default", {"thread_id": "thread_1", "answer_id": "msg_2", "state": "ok"})
    (reviewed,) = _lines(path.parent / "answer_review.jsonl")
    assert reviewed["schema"] == 1 and reviewed["by"] == program() and reviewed["at"] == reviewed["updated"]
    store.put("answer_save", "save_1", "default", {"thread_id": "thread_1", "answer_id": "msg_2", "number": 1,
                                                   "text": "Three."})
    from memorive.platform.records.notes import read_note
    (version,) = sorted((path.parent / "answers").glob("*.md"))
    header = read_note(version).header
    assert header["schema"] == 1 and header["by"] == program() and header["at"] == header["updated"]
