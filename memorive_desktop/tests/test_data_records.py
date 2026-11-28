"""The data file formats of DATA_FILES.md (memorive/platform/records) and the folder policy that lists the
new folders."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from memorive.platform.folders.policy import ProfileFolderManager, _validate_policy, load_folder_management_policy
from memorive.platform.records import (
    append,
    current,
    erase,
    label,
    month_file,
    move_to_history,
    new_id,
    parse_ref,
    pick_label,
    read_lines,
    read_note,
    write_note,
)


# Ids, labels and references

def test_new_ids_sort_by_time_and_differ():
    early = new_id("K", now_ms=1_700_000_000_000, random_bytes=b"\xff" * 10)
    late = new_id("K", now_ms=1_700_000_000_001, random_bytes=b"\x00" * 10)
    assert early < late
    assert len(early) == len("K-") + 26
    assert new_id("K") != new_id("K")


def test_label_is_short_and_moves_aside_on_collision():
    first = label("P", "default")
    assert first.startswith("P-") and len(first) == 6
    assert pick_label("P", "default", set()) == first
    assert pick_label("P", "default", {first}) == label("P", "default", 6)
    with pytest.raises(ValueError, match="RECORD_LABEL_TAKEN"):
        pick_label("P", "default", {label("P", "default", n) for n in (4, 6, 8)})


@pytest.mark.parametrize(("text", "parts"), [
    ("Smith2024#c0042", ("Smith2024", "c0042", None)),
    ("A-01JDK3M8Q2@2", ("A-01JDK3M8Q2", None, 2)),
    ("thread3f2a#m42@3", ("thread3f2a", "m42", 3)),
    ("fb_91c0", ("fb_91c0", None, None)),
    ("default:doc_1:3#c2", ("default:doc_1:3", "c2", None)),
])
def test_references_split(text, parts):
    ref = parse_ref(text)
    assert (ref.id, ref.part, ref.version) == parts
    assert str(ref) == text


@pytest.mark.parametrize("text", ["", "a b", "x@0", "x@v", "x#", "../x", None])
def test_bad_references_are_refused(text):
    with pytest.raises(ValueError, match="RECORD_REF_INVALID"):
        parse_ref(text)


# Line records

def test_lines_are_appended_sorted_and_the_last_one_counts(tmp_path):
    path = tmp_path / "work" / "memory.jsonl"
    append(path, {"kind": "memory", "id": "mem_1", "text": "SI units", "revision": 1})
    append(path, {"kind": "memory", "id": "mem_2", "text": "答案用中文", "revision": 1})
    append(path, {"kind": "memory", "id": "mem_1", "text": "SI units only", "revision": 2})
    raw = path.read_bytes()
    assert b"\r" not in raw and not raw.startswith(b"\xef\xbb\xbf")
    assert raw.splitlines()[0] == b'{"id":"mem_1","kind":"memory","revision":1,"text":"SI units"}'
    lines = read_lines(path)
    assert lines.problems == []
    now = current(lines.records)
    assert list(now) == ["mem_1", "mem_2"]
    assert now["mem_1"]["text"] == "SI units only"


def test_a_cut_off_last_line_is_reported_and_cut_away_by_the_next_append(tmp_path):
    path = tmp_path / "records.jsonl"
    append(path, {"kind": "decision", "id": "R-1", "text": "a"})
    with path.open("ab") as stream:
        stream.write(b'{"id":"R-2","kind":"deci')
    lines = read_lines(path)
    assert [r["id"] for r in lines.records] == ["R-1"]
    assert lines.problems == ["LINE_CUT_OFF:2"]
    append(path, {"kind": "decision", "id": "R-3", "text": "c"})
    again = read_lines(path)
    assert [r["id"] for r in again.records] == ["R-1", "R-3"] and again.problems == []


def test_a_damaged_middle_line_is_reported_not_dropped_silently(tmp_path):
    path = tmp_path / "records.jsonl"
    path.write_bytes(b'{"id":"R-1","kind":"x"}\nnot json\n{"id":"R-2","kind":"x"}\n')
    lines = read_lines(path)
    assert [r["id"] for r in lines.records] == ["R-1", "R-2"]
    assert lines.problems == ["LINE_INVALID:2"]


def test_lines_need_an_id_and_a_kind(tmp_path):
    for record in ({"kind": "x"}, {"id": "a" + chr(10) + "b", "kind": "x"}, {"id": "", "kind": "x"}, {"id": "R-1"}):
        with pytest.raises(ValueError):
            append(tmp_path / "r.jsonl", record)
    assert read_lines(tmp_path / "missing.jsonl").records == []


def test_erasing_leaves_no_text_in_any_line(tmp_path):
    path = tmp_path / "memory.jsonl"
    append(path, {"kind": "memory", "id": "mem_1", "text": "my secret plan", "revision": 1})
    append(path, {"kind": "memory", "id": "mem_2", "text": "keep me", "revision": 1})
    append(path, {"kind": "memory", "id": "mem_1", "text": "my secret plan, revised", "revision": 2})
    assert erase(path, "mem_1", ["text"]) == 2
    assert b"secret" not in path.read_bytes()
    assert current(read_lines(path).records)["mem_2"]["text"] == "keep me"
    assert erase(path, "mem_1", ["text"]) == 0


def test_erasing_works_past_a_cut_off_last_line(tmp_path):
    path = tmp_path / "memory.jsonl"
    append(path, {"kind": "memory", "id": "mem_1", "text": "my secret plan", "revision": 1})
    with path.open("ab") as stream:
        stream.write(b'{"id":"mem_2","kind":"memory","text":"half')
    assert erase(path, "mem_1", ["text"]) == 1
    assert b"secret" not in path.read_bytes() and b"half" not in path.read_bytes()
    assert read_lines(path).problems == []


def test_undo_on_error_puts_files_back_latest_first(tmp_path):
    from memorive.platform.records.lines import remove_file, undo_on_error, write_atomic
    kept, new, gone = tmp_path / "kept.jsonl", tmp_path / "new.md", tmp_path / "gone.md"
    append(kept, {"kind": "x", "id": "R-1"})
    gone.write_bytes(b"old")
    before = kept.read_bytes()
    with pytest.raises(RuntimeError):
        with undo_on_error():
            append(kept, {"kind": "x", "id": "R-2"})
            write_atomic(new, b"new")
            remove_file(gone)
            write_note(tmp_path / "k.md", {"id": "K-1"}, "x")
            move_to_history(tmp_path / "k.md")
            raise RuntimeError
    assert kept.read_bytes() == before and not new.exists() and gone.read_bytes() == b"old"
    assert not (tmp_path / "k.md").exists() and not (tmp_path / "history" / "k.md").exists()


def test_month_files():
    assert month_file("records", "2026-11-27T10:12:03+08:00").name == "2026-11.jsonl"
    with pytest.raises(ValueError):
        month_file("records", "yesterday")


# File records

def test_a_file_record_round_trips_and_reads_as_yaml_front_matter(tmp_path):
    path = tmp_path / "knowledge" / "[K-4F2A] Sleep.md"
    header = {"id": "fb_91c0", "kind": "knowledge", "schema": 1, "status": "active", "revision": 3,
              "basis": [{"ref": "Smith2024#c0042", "quote": "低 12%: yes"}]}
    write_note(path, header, "Subjects scored 12% lower.\r\nSecond line")
    raw = path.read_text(encoding="utf-8")
    assert raw.startswith('---\nid: "fb_91c0"\nkind: "knowledge"\n')
    assert "\r" not in raw
    note = read_note(path)
    assert note.header == header
    assert note.body == "Subjects scored 12% lower.\nSecond line\n"
    yaml = pytest.importorskip("yaml")
    front = raw.split("---\n")[1]
    assert yaml.safe_load(front) == header


@pytest.mark.parametrize("text", [
    "no header\n",
    "---\nid: fb_1\n---\n",
    "---\nid: \"fb_1\"\n",
    "---\nBad Key: 1\nid: \"fb_1\"\n---\n",
    "---\nkind: \"x\"\n---\n",
])
def test_bad_file_records_are_refused(tmp_path, text):
    path = tmp_path / "bad.md"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match="RECORD_FILE_"):
        read_note(path)


def test_a_replaced_version_moves_to_history_unchanged(tmp_path):
    path = tmp_path / "[K-4F2A] Sleep.md"
    write_note(path, {"id": "fb_1", "kind": "knowledge"}, "old")
    before = path.read_bytes()
    moved = move_to_history(path)
    assert moved == tmp_path / "history" / "[K-4F2A] Sleep.md"
    assert moved.read_bytes() == before and not path.exists()
    write_note(path, {"id": "fb_1", "kind": "knowledge"}, "old")
    with pytest.raises(ValueError, match="RECORD_HISTORY_TAKEN"):
        move_to_history(path)


# Folder policy r1.1

def test_the_policy_lists_the_data_folders(tmp_path):
    manager = ProfileFolderManager(tmp_path)
    for logical, name in {"PROJECTS": "projects", "LIBRARY": "library", "GLOBAL": "global",
                          "LEDGER": "ledger", "INDEX": "index"}.items():
        assert manager.path_for(logical) == (tmp_path / name).resolve()
    payload = load_folder_management_policy().payload
    assert payload["revision"] == "r1.1"
    assert set(payload["reserved_directories"]) == {"extensions", "runtime", "trash"}
    assert payload["document_artifacts"]["folder_manifest_schemas"]["write"] == "DesktopDocumentFolderManifest-v2"


def test_a_reserved_name_may_not_be_given_to_a_folder():
    payload = json.loads(json.dumps(load_folder_management_policy().payload))
    payload["profile_directories"]["TRASH"] = "trash"
    with pytest.raises(ValueError, match="FOLDER_POLICY_RESERVED_DIRECTORY_TAKEN"):
        _validate_policy(payload)


# README.md and AGENTS.md of the data root

def test_the_guides_are_written_in_the_interface_language_and_again_when_changed(tmp_path):
    from memorive.platform.records.guides import AGENTS, MARK, README, write_guides
    assert write_guides(tmp_path, "zh-CN") == []
    assert (tmp_path / "README.md").read_text("utf-8") == MARK + "\n" + README["zh-CN"]
    assert (tmp_path / "AGENTS.md").read_text("utf-8") == MARK + "\n" + AGENTS  # English only
    (tmp_path / "README.md").write_text(MARK + "\nedited", "utf-8")
    write_guides(tmp_path, "ja-JP")  # a language without its text yet gets the Chinese one
    assert (tmp_path / "README.md").read_text("utf-8") == MARK + "\n" + README.get("ja-JP", README["zh-CN"])


def test_the_data_folder_has_the_file_formats_of_this_version_and_the_guides_link_them(tmp_path):
    """Read with no network too: the guides link DATA_FILES.md next to them, the copy the program carries."""
    from memorive.platform.records.guides import AGENTS, DATA_FILES_SHIPPED, MARK, README, write_guides
    assert write_guides(tmp_path, "zh-CN") == []
    assert (tmp_path / "DATA_FILES.md").read_text("utf-8") == MARK + "\n" + DATA_FILES_SHIPPED.read_text("utf-8")
    assert "](DATA_FILES.md)" in README["zh-CN"] and "](DATA_FILES.md)" in AGENTS
    assert "DATA_FILES.md" in DATA_FILES_SHIPPED.read_text("utf-8").split("## Names of folders and files")[0]  # the layout names it

    assert write_guides(tmp_path / "new", "zh-CN", formats=tmp_path / "gone.md") == ["GUIDE_NOT_WRITTEN:DATA_FILES.md:FileNotFoundError"]
    assert (tmp_path / "new" / "README.md").is_file() and not (tmp_path / "new" / "DATA_FILES.md").exists()


def test_the_package_carries_the_file_formats_at_its_root():
    resources = json.loads((Path(__file__).resolve().parents[1] / "BUILD_RESOURCES.json").read_text("utf-8"))["files"]
    assert {"source": "memorive_desktop/DATA_FILES.md", "destination": "DATA_FILES.md"}.items() <= next(
        row for row in resources if row["destination"] == "DATA_FILES.md").items()


def test_a_guide_of_the_users_own_is_left_as_it_is(tmp_path):
    from memorive.platform.records.guides import write_guides
    (tmp_path / "AGENTS.md").write_text("# My rules\n", "utf-8")
    assert write_guides(tmp_path, "zh-CN") == ["GUIDE_KEPT:AGENTS.md"]
    assert (tmp_path / "AGENTS.md").read_text("utf-8") == "# My rules\n"


@pytest.mark.skipif(not hasattr(__import__("ctypes"), "windll"), reason="holds a file the Windows way")
def test_a_file_held_by_another_program_does_not_keep_the_others_from_being_put_back(tmp_path):
    import ctypes
    from memorive.platform.records.lines import append, undo_on_error, write_atomic
    materials, excerpts = tmp_path / "materials.jsonl", tmp_path / "materials" / "m1.jsonl"
    append(materials, {"id": "m1", "kind": "material", "revision": 1, "text": "old"})
    write_atomic(excerpts, b'{"id":"m1-c1","text":"old"}\n', journal=False)
    before = materials.read_bytes(), excerpts.read_bytes()
    kernel = ctypes.windll.kernel32
    kernel.CreateFileW.restype = ctypes.c_void_p
    handle = kernel.CreateFileW(str(excerpts), 0x80000000, 1, None, 3, 0, None)  # others may read, not replace
    try:
        with pytest.raises(OSError):
            with undo_on_error() as state:
                append(materials, {"id": "m1", "kind": "material", "revision": 2, "text": "new"})
                write_atomic(excerpts, b'{"id":"m1-c1","text":"new"}\n')
    finally:
        kernel.CloseHandle(ctypes.c_void_p(handle))
    assert (materials.read_bytes(), excerpts.read_bytes()) == before
    assert state.undone


def test_a_later_versions_line_in_another_month_stops_this_versions_line_in_this_month(tmp_path):
    records = tmp_path / "work" / "records"
    records.mkdir(parents=True)
    (records / "2026-10.jsonl").write_text(
        json.dumps({"id": "R-1", "kind": "progress", "schema": 99, "text": "later version"}) + "\n", encoding="utf-8")
    assert read_lines(records / "2026-10.jsonl").problems == ["SCHEMA_NEWER:1:R-1"]
    with pytest.raises(ValueError, match="RECORD_SCHEMA_NEWER"):
        append(records / "2026-11.jsonl", {"id": "R-1", "kind": "progress", "schema": 1, "text": "this version"})
    append(records / "2026-11.jsonl", {"id": "R-2", "kind": "progress", "schema": 1, "text": "another record"})
    append(tmp_path / "work" / "works.jsonl", {"id": "R-1", "kind": "work", "schema": 1})  # not a month's file
    assert [r["id"] for r in read_lines(records / "2026-11.jsonl").records] == ["R-2"]
