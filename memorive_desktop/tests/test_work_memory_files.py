"""The working memory of a project kept in files (research/workspace/work_files.py, DATA_FILES.md).

What an agent writes goes to projects/[P-xxxx] <name>/work/ before the database commits; the database can be made
again from the files alone; STATE.md says where the project stands; conventions.md is the user's and inbox.md is
for notes an agent left while memo was not running.
"""
from __future__ import annotations

import json
import os
import shutil

import pytest

from memorive.platform.records.lines import read_lines
from memorive.research.workspace import work_files, work_memory
from memorive.research.workspace.file_kinds import data_files
from memorive.research.workspace.service import ResearchWorkspace
from memorive.research.workspace.store import Store
from memorive.research.workspace.work_memory import WorkMemory

KINDS = ["project", "work", "work_record", "work_version"]
CLAUDE = {"client_id": "dev_claude", "name": "Claude"}
CODEX = {"client_id": "dev_codex", "name": "Codex"}


@pytest.fixture
def data_root(tmp_path):
    return tmp_path / "data"


@pytest.fixture
def ws(data_root):
    made = ResearchWorkspace(data_root / "workspace" / "research_workspace", recover=True)
    yield made
    made.close()


def _folder(data_root):
    (folder,) = [p for p in (data_root / "projects").iterdir() if (p / "project.json").is_file()]
    return folder


def _begin(ws, by=CLAUDE, **more):
    return WorkMemory(ws).update("default", by, name="Last reply missing", next_step="Compare the recordings", records=[
        {"kind": "progress", "text": "Reproduced on the second branch.", "source": "commit 1a2b3c"},
        {"kind": "convention", "text": "Answer in Chinese.", "applies": "conversation"}], **more)


def test_what_an_agent_writes_is_in_the_project_folder(ws, data_root):
    made = _begin(ws)
    folder = _folder(data_root)

    works = read_lines(folder / "work" / "works.jsonl").records
    assert [(w["id"], w["kind"], w["name"], w["revision"]) for w in works][-1] == (made["work"]["work_id"], "work", "Last reply missing", 2)
    (records_file,) = (folder / "work" / "records").glob("*.jsonl")
    records = read_lines(records_file).records
    assert [(r["kind"], r["text"], r["source"]) for r in records] == [
        ("progress", "Reproduced on the second branch.", "commit 1a2b3c"), ("convention", "Answer in Chinese.", "")]
    (versions_file,) = (folder / "work" / "versions").glob("*.jsonl")
    assert {v["of"] for v in read_lines(versions_file).records} == {made["work"]["work_id"], *(r["record_id"] for r in made["records"])}
    state = (folder / "STATE.md").read_text(encoding="utf-8")
    assert "Last reply missing" in state and "Next: Compare the recordings" in state and "Answer in Chinese." in state
    assert work_files.user_conventions(folder) == "" and work_files.inbox_notes(folder) == ("", "")


def test_a_rebuild_from_the_files_gives_the_same_rows(ws, data_root):
    made = _begin(ws)
    WorkMemory(ws).update("default", CODEX, work_id=made["work"]["work_id"], version=made["work"]["version"], status="paused", records=[
        {"record_id": made["records"][0]["record_id"], "version": 1, "text": "Reproduced on both branches."}])
    before = ws.store.snapshot(KINDS)
    shutil.rmtree(data_root / "index")
    with ws.store.tx() as db:
        db.execute("DELETE FROM objects WHERE kind IN ('work','work_record','work_version')")

    report = ws.store.rebuild_from_files()

    assert report["problems"] == [] and report["duplicates"] == []
    # One work and its two records; a version is kept each time one of them is saved: the work twice (made, then
    # paused), the first record twice (written, then changed), the second record once.
    assert report["records"] == {"project": 1, "work": 1, "work_record": 2, "work_version": 5}
    assert ws.store.snapshot(KINDS) == before


def test_a_write_whose_file_fails_leaves_the_database_unchanged(ws, monkeypatch):
    def full(path, record):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(work_files, "append", full)
    with pytest.raises(OSError):
        _begin(ws)
    assert ws.store.list("work", "default") == [] and ws.store.list("work_record", "default") == []


def test_the_start_brings_the_database_up_to_files_written_before_a_crash(ws, data_root):
    _begin(ws)
    before = ws.store.snapshot(KINDS)
    # The files were written, then the program stopped before the commit.
    with ws.store.tx() as db:
        db.execute("DELETE FROM objects WHERE kind IN ('work','work_record','work_version')")

    report = Store(ws.store.root, files=data_files(ws.store.root)).bring_up_to_files()

    assert report["restored"] == 6  # the work, its two records, and the version saved of each of the three
    assert ws.store.snapshot(KINDS) == before


def test_records_from_before_files_are_exported_once(data_root):
    root = data_root / "workspace" / "research_workspace"
    old = ResearchWorkspace(root, recover=True)
    try:
        old.store.files = None  # a version without files
        _begin(old)
        before = old.store.snapshot(KINDS)
    finally:
        old.close()
    store = Store(root, files=data_files(root))

    first = store.bring_up_to_files()
    lines = sorted(p.read_bytes() for p in (data_root / "projects").rglob("*.jsonl"))
    again = Store(root, files=data_files(root)).bring_up_to_files()

    # The rows of the one update: the work, two records, a version of each.
    assert len([key for key in first["exported"] if not key.startswith("project:")]) == 6
    assert again["exported"] == []
    assert sorted(p.read_bytes() for p in (data_root / "projects").rglob("*.jsonl")) == lines
    store.rebuild_from_files()
    assert store.snapshot(KINDS) == before


def test_a_line_cut_off_by_a_crash_is_reported_and_does_not_stop_the_next_write(ws, data_root):
    made = _begin(ws)
    works = _folder(data_root) / "work" / "works.jsonl"
    with works.open("ab") as stream:
        stream.write(b'{"id":"half')

    assert any(p.startswith("LINE_CUT_OFF") for p in ws.store.files.scan().problems)
    WorkMemory(ws).update("default", CODEX, work_id=made["work"]["work_id"], version=made["work"]["version"], next_step="Write the test")
    assert ws.store.files.scan().problems == []
    assert ws.store.get("work", made["work"]["work_id"])["next_step"] == "Write the test"


def test_a_record_changed_in_a_later_month_counts_with_its_new_text(ws, data_root, monkeypatch):
    monkeypatch.setattr(work_memory, "now", lambda: "2026-11-30T23:00:00+00:00")
    made = _begin(ws)
    monkeypatch.setattr(work_memory, "now", lambda: "2026-12-01T09:00:00+00:00")
    WorkMemory(ws).update("default", CODEX, work_id=made["work"]["work_id"], records=[
        {"record_id": made["records"][0]["record_id"], "version": 1, "text": "Reproduced in December too."}])
    before = ws.store.snapshot(KINDS)
    # Every line of a record is in the month it was first written; its versions in the months they were saved.
    assert sorted(p.name for p in (_folder(data_root) / "work" / "records").iterdir()) == ["2026-11.jsonl"]
    assert sorted(p.name for p in (_folder(data_root) / "work" / "versions").iterdir()) == ["2026-11.jsonl", "2026-12.jsonl"]

    ws.store.rebuild_from_files()

    assert ws.store.snapshot(KINDS) == before
    assert ws.store.get("work_record", made["records"][0]["record_id"])["text"] == "Reproduced in December too."


def test_the_users_conventions_and_an_agents_inbox_reach_the_next_agent(ws, data_root):
    made = _begin(ws)
    folder = _folder(data_root)
    (folder / "conventions.md").write_text(work_files.CONVENTIONS_START + "\nNever push without asking.\n", encoding="utf-8")
    with (folder / "inbox.md").open("a", encoding="utf-8") as inbox:
        inbox.write("Tried the cache fix; it did not help.\n")

    found = WorkMemory(ws).resume("default", made["work"]["work_id"])

    assert "Never push without asking." in found["conventions_file"]
    assert found["inbox"]["notes"] == "Tried the cache fix; it did not help."
    stale = WorkMemory(ws).update("default", CODEX, work_id=made["work"]["work_id"], records=[
        {"kind": "progress", "text": "Looked at the logs."}], inbox_filed="0" * 64)
    assert stale["inbox_emptied"] is False
    filed = WorkMemory(ws).update("default", CODEX, work_id=made["work"]["work_id"], records=[
        {"kind": "progress", "text": "Tried the cache fix; it did not help."}], inbox_filed=found["inbox"]["sha256"])
    assert filed["inbox_emptied"] is True
    assert "inbox" not in WorkMemory(ws).resume("default", made["work"]["work_id"])
    assert (folder / "conventions.md").read_text(encoding="utf-8").endswith("Never push without asking.\n")


def test_a_damaged_line_is_named_and_the_others_are_read(ws, data_root):
    _begin(ws)
    (records_file,) = (_folder(data_root) / "work" / "records").glob("*.jsonl")
    lines = records_file.read_bytes().split(b"\n")
    records_file.write_bytes(lines[0] + b"\nnot json\n" + b"\n".join(lines[1:]))

    scan = ws.store.files.scan()

    assert any(p.startswith("LINE_INVALID:2:projects/") for p in scan.problems)
    assert len([key for key in scan.entries if key[0] == "work_record"]) == 2


def test_the_schema_lets_an_agent_say_the_inbox_is_filed():
    # What an agent is shown: the parameter exists, takes a sha256, and resume tells it to pass one.
    properties = work_memory.SCHEMAS["memo.work_update"]["properties"]
    assert properties["inbox_filed"]["maxLength"] == 64
    assert "inbox_filed" in work_memory.DESCRIPTIONS["memo.work_resume"]


@pytest.mark.skipif(os.name != "nt", reason="a file held open without delete sharing is a Windows case")
def test_an_inbox_another_program_holds_open_is_left_and_the_update_still_succeeds(ws, data_root):
    made = _begin(ws)
    folder = _folder(data_root)
    with (folder / "inbox.md").open("a", encoding="utf-8") as inbox:
        inbox.write("Tried the cache fix; it did not help.\n")
    found = WorkMemory(ws).resume("default", made["work"]["work_id"])

    with (folder / "inbox.md").open("rb"):  # Python opens without delete sharing, like Word or a sync client
        done = WorkMemory(ws).update("default", CODEX, work_id=made["work"]["work_id"], records=[
            {"kind": "progress", "text": "Tried the cache fix; it did not help."}], inbox_filed=found["inbox"]["sha256"])

    assert done["inbox_emptied"] is False
    assert WorkMemory(ws).resume("default", made["work"]["work_id"])["inbox"]["notes"] == "Tried the cache fix; it did not help."
    texts = [r["text"] for r in ws.store.list("work_record", "default")]
    assert texts.count("Tried the cache fix; it did not help.") == 1


def test_state_md_is_made_once_per_update_after_it_committed(ws, data_root, monkeypatch):
    made = _begin(ws)
    calls = []
    real = work_files.write_state

    def watched(folder, works, records, *more):
        # Read with a connection of its own: what the page is made from is committed already.
        calls.append(sorted(r["text"] for r in Store(ws.store.root).list("work_record", "default")))
        return real(folder, works, records, *more)

    monkeypatch.setattr(work_files, "write_state", watched)
    WorkMemory(ws).update("default", CODEX, work_id=made["work"]["work_id"], version=made["work"]["version"],
                          next_step="Write the test", records=[{"kind": "decision", "text": "Use the second way."},
                                                               {"kind": "lesson", "text": "The cache was not it."}])

    assert len(calls) == 1
    assert {"Use the second way.", "The cache was not it."} <= set(calls[0])
    assert "Next: Write the test" in (_folder(data_root) / "STATE.md").read_text(encoding="utf-8")


def _power_lost_at_the_second_line(monkeypatch):
    """The process ends while the second line of a write is written: nothing is put back, nothing committed."""
    import contextlib
    import memorive.platform.records.lines as lines
    real, calls = work_files.append, []

    def append(path, record):
        calls.append(record["id"])
        if len(calls) == 2:
            raise KeyboardInterrupt
        return real(path, record)

    monkeypatch.setattr(lines, "undo_on_error", contextlib.nullcontext)
    monkeypatch.setattr(work_files, "append", append)


def test_a_new_work_a_crash_stopped_after_its_first_line_is_undone(ws, data_root, monkeypatch):
    before = ws.store.snapshot(KINDS)
    _power_lost_at_the_second_line(monkeypatch)
    with pytest.raises(KeyboardInterrupt):
        _begin(ws)
    monkeypatch.undo()

    first = Store(ws.store.root, files=data_files(ws.store.root)).bring_up_to_files()
    again = Store(ws.store.root, files=data_files(ws.store.root)).bring_up_to_files()

    assert first["problems"] == [] and any(key.startswith("work:") for key in first["undone"])
    assert again["undone"] == [] and again["restored"] == 0
    assert ws.store.snapshot(KINDS) == before  # the work that was begun is not there, now or after a second start
    assert WorkMemory(ws).update("default", CLAUDE, name="Begun again")["work"]["name"] == "Begun again"


def test_an_update_a_crash_stopped_in_its_middle_stays_undone_at_the_next_start(ws, data_root, monkeypatch):
    made = _begin(ws)
    before = ws.store.snapshot(KINDS)
    _power_lost_at_the_second_line(monkeypatch)
    with pytest.raises(KeyboardInterrupt):
        WorkMemory(ws).update("default", CODEX, work_id=made["work"]["work_id"], version=made["work"]["version"],
                              status="paused", records=[{"kind": "decision", "text": "Use the second way."}])
    monkeypatch.undo()
    works = _folder(data_root) / "work" / "works.jsonl"
    assert read_lines(works).records[-1]["status"] == "paused"  # the half: the work's new line is in its file

    first = Store(ws.store.root, files=data_files(ws.store.root)).bring_up_to_files()
    again = Store(ws.store.root, files=data_files(ws.store.root)).bring_up_to_files()

    assert first["problems"] == [] and again["undone"] == [] and again["restored"] == 0
    assert ws.store.snapshot(KINDS) == before
    # The work's last line is the version the database kept, though its revision is lower than the half's.
    assert read_lines(works).records[-1]["status"] == "active"
    ws.store.rebuild_from_files()
    assert ws.store.snapshot(KINDS) == before


def _inbox_with_a_note(ws, data_root):
    made = _begin(ws)
    folder = _folder(data_root)
    with (folder / "inbox.md").open("a", encoding="utf-8") as inbox:
        inbox.write("Tried the cache fix; it did not help.\n")
    return made, folder, WorkMemory(ws).resume("default", made["work"]["work_id"])["inbox"]


def test_the_inbox_is_not_emptied_by_a_call_that_writes_nothing_down(ws, data_root):
    made, folder, inbox = _inbox_with_a_note(ws, data_root)
    before = (folder / "inbox.md").read_bytes()

    with pytest.raises(ValueError, match="INBOX_FILED_NEEDS_RECORDS"):
        WorkMemory(ws).update("default", CODEX, work_id=made["work"]["work_id"], inbox_filed=inbox["sha256"])

    assert (folder / "inbox.md").read_bytes() == before


def test_the_notes_of_an_emptied_inbox_are_kept_in_the_files_with_the_records_they_became(ws, data_root):
    made, folder, inbox = _inbox_with_a_note(ws, data_root)

    done = WorkMemory(ws).update("default", CODEX, work_id=made["work"]["work_id"], records=[
        {"kind": "progress", "text": "The cache fix did not help."}], inbox_filed=inbox["sha256"])

    assert done["inbox_emptied"] is True
    assert "Tried the cache fix" not in (folder / "inbox.md").read_text(encoding="utf-8")
    (kept,) = [line for path in (folder / "work" / "inbox").glob("*.jsonl") for line in read_lines(path).records]
    assert kept["id"] == inbox["sha256"] and kept["notes"] == "Tried the cache fix; it did not help."
    assert kept["records"] == done["records"]
    with ws.store.tx() as db:  # the database is an index: made again from the files, the filing is still known
        db.execute("DELETE FROM objects WHERE kind='work_inbox'")
    ws.store.rebuild_from_files()
    assert ws.store.get("work_inbox", inbox["sha256"])["notes"] == "Tried the cache fix; it did not help."


def test_filing_the_same_notes_again_gives_the_records_of_the_first_time(ws, data_root):
    made, folder, inbox = _inbox_with_a_note(ws, data_root)
    note = [{"kind": "progress", "text": "The cache fix did not help."}]
    with (folder / "inbox.md").open("rb"):  # held open: the first call cannot empty it (or a crash stopped it there)
        first = WorkMemory(ws).update("default", CODEX, work_id=made["work"]["work_id"], records=note,
                                      inbox_filed=inbox["sha256"])
    assert first["inbox_emptied"] is False or os.name != "nt"

    again = WorkMemory(ws).update("default", CODEX, work_id=made["work"]["work_id"], records=note,
                                  inbox_filed=inbox["sha256"])

    assert again["records"] == first["records"]
    texts = [r["text"] for r in ws.store.list("work_record", "default")]
    assert texts.count("The cache fix did not help.") == 1
    assert "Tried the cache fix" not in (folder / "inbox.md").read_text(encoding="utf-8")


def test_what_an_editor_saves_after_the_notes_were_read_is_not_emptied(ws, data_root):
    made, folder, inbox = _inbox_with_a_note(ws, data_root)
    with (folder / "inbox.md").open("a", encoding="utf-8") as editor:
        editor.write("A second note, saved after memo read the first.\n")

    done = WorkMemory(ws).update("default", CODEX, work_id=made["work"]["work_id"], records=[
        {"kind": "progress", "text": "The cache fix did not help."}], inbox_filed=inbox["sha256"])

    assert done["inbox_emptied"] is False
    assert "A second note" in (folder / "inbox.md").read_text(encoding="utf-8")
