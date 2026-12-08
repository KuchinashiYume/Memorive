"""Records of the research workspace kept in files (DATA_FILES.md): the file is written before the database
commits, the start brings the database up to the files, and a rebuild from the files alone gives the same rows.
Projects are the first kind kept in files (research/workspace/project_files.py)."""
from __future__ import annotations

import json
import shutil

import pytest

from memorive.platform.records.datafiles import Entry
from memorive.research.workspace.file_kinds import data_files
from memorive.research.workspace.service import ResearchWorkspace
from memorive.research.workspace.store import Store, digest


@pytest.fixture
def data_root(tmp_path):
    return tmp_path / "data"


def _store(data_root):
    root = data_root / "workspace" / "research_workspace"
    return Store(root, files=data_files(root))


def _project_files(data_root):
    return sorted((data_root / "projects").glob("*/project.json"))


def test_only_a_workspace_inside_a_data_folder_keeps_files(tmp_path, data_root):
    assert data_files(tmp_path / "somewhere") is None
    assert data_files(data_root / "workspace" / "research_workspace").root == data_root.resolve()


def test_a_new_workspace_writes_its_default_project_to_a_file(data_root):
    workspace = ResearchWorkspace(data_root / "workspace" / "research_workspace", recover=True)
    try:
        (path,) = _project_files(data_root)
        payload = json.loads(path.read_text(encoding="utf-8"))
        assert payload["id"] == "default" and payload["kind"] == "project" and payload["revision"] == 1
        assert path.parent.name.startswith("[P-") and path.parent.name.endswith(payload["name"])
        assert workspace.files_report["restored"] == 0 and workspace.files_report["exported"] == []
        renamed = workspace.project_save("Sleep study", project="default", expected_revision=1)
        assert renamed["revision"] == 2
        (again,) = _project_files(data_root)
        assert again == path  # named once: a rename changes the file, not the folder
        assert json.loads(again.read_text(encoding="utf-8"))["name"] == "Sleep study"
    finally:
        workspace.close()


def test_a_rebuild_from_files_gives_the_same_rows(data_root):
    store = _store(data_root)
    store.put("project", "project_a", "project_a", {"name": "A", "vault": None, "index_epoch": 0})
    store.put("project", "project_a", "project_a", {"name": "A2", "vault": None, "index_epoch": 3})
    store.put("project", "project_b", "project_b", {"name": "B/C: 新", "vault": None, "index_epoch": 0})
    before = store.snapshot(["project"])
    shutil.rmtree(data_root / "index")
    with store.tx() as db:
        db.execute("DELETE FROM objects WHERE kind='project'")
    report = store.rebuild_from_files()
    assert (report["records"], report["duplicates"], report["problems"]) == ({"project": 3}, [], [])
    assert store.snapshot(["project"]) == before
    assert [r["path"].split("/")[0] for r in store.files.catalog.find("project_a")] == ["projects"]
    assert json.loads((data_root / "index" / "BUILD.json").read_text(encoding="utf-8"))["records"] == {"project": 3}


def test_a_write_whose_file_fails_leaves_the_database_unchanged(data_root, monkeypatch):
    store = _store(data_root)
    kind = store.files.kinds["project"]

    def broken(files, entry):
        raise OSError("disk full")

    monkeypatch.setattr(kind, "write", broken)
    with pytest.raises(OSError):
        store.put("project", "project_a", "project_a", {"name": "A", "vault": None, "index_epoch": 0})
    assert store.get("project", "project_a") is None


def test_the_start_brings_the_database_up_to_a_file_written_before_a_crash(data_root):
    store = _store(data_root)
    store.put("project", "project_a", "project_a", {"name": "A", "vault": None, "index_epoch": 0})
    row = store.get("project", "project_a")
    # The file of revision 2 was written, then the program stopped before the commit.
    store.files.write([Entry("project", "project_a", "project_a", {"name": "A after", "vault": None, "index_epoch": 1},
                             row["revision"] + 1, "2026-11-28T09:00:00+00:00")])
    assert store.get("project", "project_a")["revision"] == row["revision"]
    report = _store(data_root).bring_up_to_files()
    assert report["restored"] == 1
    assert store.get("project", "project_a")["name"] == "A after"
    assert store.get("project", "project_a")["revision"] == row["revision"] + 1


def test_records_from_before_files_are_exported_once_after_a_backup(data_root):
    root = data_root / "workspace" / "research_workspace"
    old = Store(root)
    old.put("project", "old_one", "old_one", {"name": "from before files", "vault": None, "index_epoch": 0})
    old.put("project", "old_one", "old_one", {"name": "from before files", "vault": None, "index_epoch": 2})
    before = old.snapshot(["project"])
    store = _store(data_root)
    with pytest.raises(ValueError, match="REBUILD_FILES_BEHIND:project:default project:old_one"):
        store.rebuild_from_files()
    report = store.bring_up_to_files()
    assert report["exported"] == ["project:default", "project:old_one"]
    backup = root / Store.BACKUP_NAME
    kept = backup.read_bytes()
    assert store.snapshot(["project"]) == before
    assert _store(data_root).bring_up_to_files()["exported"] == []
    assert len(_project_files(data_root)) == 2
    assert backup.read_bytes() == kept
    store.rebuild_from_files()
    assert store.snapshot(["project"]) == before


def test_a_copied_project_folder_is_reported_as_a_duplicate(data_root):
    store = _store(data_root)
    store.put("project", "project_a", "project_a", {"name": "A", "vault": None, "index_epoch": 0})
    (path,) = [p for p in _project_files(data_root) if "A" in p.parent.name]
    shutil.copytree(path.parent, path.parent.with_name(path.parent.name + " - copy"))
    report = store.rebuild_from_files()
    assert report["records"]["project"] == 2
    assert len(report["duplicates"]) == 1 and report["duplicates"][0].startswith("project:project_a:")


def test_a_damaged_project_file_is_reported(data_root):
    store = _store(data_root)
    store.put("project", "project_a", "project_a", {"name": "A", "vault": None, "index_epoch": 0})
    broken = data_root / "projects" / "[P-ZZZZ] broken"
    broken.mkdir()
    (broken / "project.json").write_text("{", encoding="utf-8")
    assert store.bring_up_to_files()["problems"] == ["PROJECT_FILE_INVALID:projects/[P-ZZZZ] broken/project.json"]


def test_the_catalog_keeps_references_both_ways_and_lists_conflicts(tmp_path):
    from memorive.platform.records.catalog import Catalog
    catalog = Catalog(tmp_path / "catalog.sqlite3")
    with catalog.tx() as db:
        catalog.put(db, kind="knowledge", identity="K-1", project="p", path="projects/x/k1.md", revision=1,
                    status="active", refs=[("basis", "Smith2024#c0042", "Smith2024")])
        catalog.put(db, kind="knowledge", identity="K-2", project="p", path="projects/x/k2.md", revision=1,
                    status="active", refs=[("replaces", "K-0", "K-0")])
        catalog.put(db, kind="knowledge", identity="K-3", project="p", path="projects/x/k3.md", revision=1,
                    status="active", refs=[("replaces", "K-0", "K-0")])
    assert catalog.resting_on("Smith2024") == [{"kind": "knowledge", "id": "K-1", "ref": "Smith2024#c0042"}]
    assert catalog.conflicts() == [{"replaced": "K-0", "records": ["knowledge:K-2", "knowledge:K-3"]}]


def test_the_rebuild_command_checks_and_rebuilds(data_root, capsys):
    from memorive.research.workspace.rebuild import main
    store = _store(data_root)
    store.put("project", "project_a", "project_a", {"name": "A", "vault": None, "index_epoch": 0})
    before = store.snapshot(["project"])
    assert main(["--data-root", str(data_root), "--check"]) == 0
    checked = json.loads(capsys.readouterr().out)
    assert checked["status"] == "CHECKED" and checked["records"] == {"project": 2} and checked["files_behind"] == []
    assert main(["--data-root", str(data_root)]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "REBUILT"
    assert store.snapshot(["project"]) == before
    assert main(["--data-root", str(data_root / "nothing")]) == 2
    assert json.loads(capsys.readouterr().out) == {"reason": "REBUILD_NOT_A_DATA_FOLDER", "status": "REFUSED"}


def test_a_deleted_workspace_database_is_made_again_from_the_files(data_root):
    from memorive.research.workspace.rebuild import structure
    store = _store(data_root)
    store.put("project", "default", "default", {"name": "renamed", "vault": None, "index_epoch": 0}, expected=1)
    before = [row for row in structure(data_root)["objects"] if row[0] == "project"]
    for path in (data_root / "workspace" / "research_workspace").glob("research_workspace_v1.sqlite3*"):
        path.unlink()
    again = _store(data_root)  # the default project comes from its file, not as a new default
    assert again.get("project", "default")["name"] == "renamed"
    assert [row for row in structure(data_root)["objects"] if row[0] == "project"] == before


def test_a_damaged_workspace_database_is_moved_aside_and_rebuilt(data_root):
    from memorive.research.workspace.rebuild import run, structure
    store = _store(data_root)
    store.put("project", "project_a", "project_a", {"name": "A", "vault": None, "index_epoch": 0})
    projects = [row for row in structure(data_root)["objects"] if row[0] == "project"]
    database = data_root / "workspace" / "research_workspace" / "research_workspace_v1.sqlite3"
    for leftover in database.parent.glob("research_workspace_v1.sqlite3-*"):
        leftover.unlink()
    database.write_bytes(b"not a database" + database.read_bytes()[14:])
    assert run(data_root, check=True)["problems"] == ["WORKSPACE_DATABASE_DAMAGED"]
    report = run(data_root)
    assert report["damaged_moved_aside"] == "research_workspace_v1.damaged-1.sqlite3"
    assert (database.parent / "research_workspace_v1.damaged-1.sqlite3").exists()
    assert [row for row in structure(data_root)["objects"] if row[0] == "project"] == projects


def test_structure_is_the_same_after_a_rebuild_and_a_kind_can_restore_rows_it_brings(data_root, monkeypatch):
    from memorive.research.workspace.rebuild import run, structure
    store = _store(data_root)
    kind = store.files.kinds["project"]
    calls = []
    monkeypatch.setattr(kind, "restored", lambda files, entry, db: calls.append(entry.id), raising=False)
    store.put("project", "project_a", "project_a", {"name": "A", "vault": None, "index_epoch": 0})
    run(data_root)
    first = structure(data_root)
    assert sorted(calls) == []  # a new store in run() has its own kinds: the patched one is not used there
    store.rebuild_from_files()
    assert sorted(calls) == ["default", "project_a"]
    assert structure(data_root) == first
    assert first["catalog"] and first["duplicates"] == []


def test_projects_are_exported_before_the_kinds_that_write_into_their_folders(data_root):
    # Memory is a kind that writes into the project folders (knowledge_files.MemoryFiles).
    root = data_root / "workspace" / "research_workspace"
    old = Store(root)
    old.put("project", "project_a", "project_a", {"name": "Named", "vault": None, "index_epoch": 0})
    old.put("memory", "mem_1", "project_a", {"text": "SI units", "active": True})
    _store(data_root).bring_up_to_files()
    folders = [p.name for p in (data_root / "projects").iterdir()]
    assert any(name.endswith("] Named") for name in folders)
    assert not any(name.endswith("] project_a") for name in folders)


class _Notes:
    """A kind of test records, one file each, for what projects do not do (deletion)."""
    kind = "note"

    def write(self, files, entry):
        from memorive.platform.records.lines import write_atomic
        path = files.root / "notes" / f"{entry.id}.json"
        write_atomic(path, json.dumps(dict(entry.body, id=entry.id, project=entry.project, revision=entry.revision,
                                           updated=entry.updated)).encode("utf-8"))
        return path

    def remove(self, files, entry):
        from memorive.platform.records.lines import remove_file
        remove_file(files.root / "notes" / f"{entry.id}.json")

    def read(self, files):
        for path in sorted((files.root / "notes").glob("*.json")):
            payload = json.loads(path.read_text(encoding="utf-8"))
            body = {k: v for k, v in payload.items() if k not in {"id", "project", "revision", "updated"}}
            yield Entry("note", payload["id"], payload["project"], body, payload["revision"], payload["updated"]), path


def _notes_store(data_root):
    from memorive.platform.records.datafiles import DataFiles
    from memorive.research.workspace.file_kinds import kinds
    return Store(data_root / "workspace" / "research_workspace", files=DataFiles(data_root, kinds() + [_Notes()]))


def test_a_write_that_fails_halfway_puts_back_the_files_it_wrote(data_root, monkeypatch):
    store = _store(data_root)
    store.put("project", "project_a", "project_a", {"name": "A", "vault": None, "index_epoch": 0})
    (path,) = [p for p in _project_files(data_root) if p.parent.name.endswith("] A")]
    before = path.read_bytes()
    kind = store.files.kinds["project"]
    original = kind.write
    calls = []

    def second_fails(files, entry):
        calls.append(entry.id)
        if len(calls) == 2:
            raise OSError("disk full")
        return original(files, entry)

    monkeypatch.setattr(kind, "write", second_fails)
    with pytest.raises(OSError):
        with store.tx() as db:
            store.put("project", "project_a", "project_a", {"name": "A", "vault": None, "index_epoch": 9}, db=db)
            store.put("project", "project_new", "project_new", {"name": "New", "vault": None, "index_epoch": 0}, db=db)
    assert path.read_bytes() == before
    assert not any(p.parent.name.endswith("] New") for p in _project_files(data_root))
    monkeypatch.setattr(kind, "write", original)
    assert _store(data_root).bring_up_to_files()["restored"] == 0
    assert store.get("project", "project_a")["index_epoch"] == 0


def test_a_commit_that_fails_puts_back_the_files(data_root, monkeypatch):
    from memorive.research.workspace import store as store_module
    store = _store(data_root)
    (path,) = _project_files(data_root)
    before = path.read_bytes()

    def failing_commit(self):
        raise store_module.sqlite3.OperationalError("database or disk is full")

    monkeypatch.setattr(store_module._Connection, "commit", failing_commit)
    with pytest.raises(store_module.sqlite3.OperationalError):
        store.put("project", "default", "default", {"name": "changed", "vault": None, "index_epoch": 0}, expected=1)
    monkeypatch.undo()
    assert path.read_bytes() == before
    assert store.get("project", "default")["revision"] == 1


def test_a_deletion_that_stopped_before_its_commit_is_finished_at_start_not_exported_again(data_root):
    store = _notes_store(data_root)
    store.put("note", "n1", "default", {"text": "keep"})
    store.put("note", "n2", "default", {"text": "to delete"})
    row = store.get("note", "n2")
    # Store.delete took the file away, then the program stopped before the commit.
    store.files.write_files([Entry("note", "n2", "default", None, row["revision"], "2026-11-28T09:00:00+00:00")])
    report = _notes_store(data_root).bring_up_to_files()
    assert report["removed"] == ["note:n2"] and report["exported"] == []
    assert store.get("note", "n2") is None and store.get("note", "n1")["text"] == "keep"
    assert not (data_root / "notes" / "n2.json").exists()


def test_store_delete_takes_the_file_away_with_the_row(data_root):
    store = _notes_store(data_root)
    store.put("note", "n1", "default", {"text": "x"})
    with store.tx() as db:
        store.delete("note", "n1", db)
    assert not (data_root / "notes" / "n1.json").exists()
    assert store.files.catalog.find("n1") == []
    assert _notes_store(data_root).bring_up_to_files()["exported"] == []


def _material(store, identity, project="default", *, chunks=(), temporary=None):
    with store.tx() as db:
        store.put("artifact", identity, project, {"project": project, "title": identity, "kind": "library",
                                                  "state": "active", "content_hash": "h", "temporary_thread": temporary}, db=db)
        db.execute("DELETE FROM chunks WHERE artifact_id=?", (identity,))
        db.executemany("INSERT INTO chunks VALUES(?,?,?,?,?,?,?,?)",
                       [(c, identity, project, f"text of {c}", 1, 2, None, digest(f"text of {c}")) for c in chunks])


def _materials(data_root):
    (folder,) = [p for p in (data_root / "projects").iterdir() if (p / "project.json").is_file()]
    return folder


def test_material_and_its_excerpts_are_kept_in_the_project_folder(data_root):
    store = _store(data_root)
    _material(store, "art_1", chunks=["ev_1", "ev_2"])
    folder = _materials(data_root)
    lines = (folder / "materials.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1 and json.loads(lines[0])["body"]["title"] == "art_1"
    head, *excerpts = [json.loads(line) for line in (folder / "materials" / "art_1.jsonl").read_text(encoding="utf-8").splitlines()]
    assert head["kind"] == "excerpts" and head["set"] == json.loads(lines[0])["excerpts"]  # the line names the set
    assert [e["id"] for e in excerpts] == ["ev_1", "ev_2"] and excerpts[0]["text"] == "text of ev_1"
    # Excerpts added without a change of the material's row (as card fields are) reach the file too.
    again = _store(data_root)
    with again.tx() as db:
        db.execute("INSERT INTO chunks VALUES('evf_1','art_1','default','a field',1,1,NULL,?)", (digest("a field"),))
    assert "evf_1" in (folder / "materials" / "art_1.jsonl").read_text(encoding="utf-8")
    # The material's line is written again with the same revision, naming the new set of excerpts.
    first, second = [json.loads(line) for line in (folder / "materials.jsonl").read_text(encoding="utf-8").splitlines()]
    head = json.loads((folder / "materials" / "art_1.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert second["revision"] == first["revision"] and second["excerpts"] == head["set"] != first["excerpts"]


def test_material_of_a_temporary_conversation_is_not_kept_in_files(data_root):
    store = _store(data_root)
    _material(store, "art_t", chunks=["ev_t"], temporary="thread_1")
    folder = _materials(data_root)
    assert not (folder / "materials.jsonl").exists() and not (folder / "materials").exists()
    assert store.bring_up_to_files()["exported"] == []
    store.rebuild_from_files()
    assert store.get("artifact", "art_t") is not None


def test_a_damaged_database_comes_back_with_the_material_and_the_excerpts_answers_cite(data_root):
    from memorive.research.workspace.rebuild import run, structure
    store = _store(data_root)
    _material(store, "art_1", chunks=["ev_1", "ev_2"])
    _material(store, "art_1", chunks=["ev_1", "ev_3"])
    kept = lambda: ([r for r in structure(data_root)["objects"] if r[0] in {"project", "artifact"}],
                    structure(data_root)["chunks"])
    before = kept()
    database = data_root / "workspace" / "research_workspace" / "research_workspace_v1.sqlite3"
    for leftover in database.parent.glob("research_workspace_v1.sqlite3-*"):
        leftover.unlink()
    database.write_bytes(b"\0" * 100)
    run(data_root)
    assert kept() == before
    assert [c[0] for c in before[1]] == ["ev_1", "ev_3"]


def test_old_material_is_exported_with_its_excerpts(data_root):
    root = data_root / "workspace" / "research_workspace"
    old = Store(root)
    with old.tx() as db:
        old.put("artifact", "art_old", "default", {"project": "default", "title": "old", "kind": "library", "state": "active"}, db=db)
        db.execute("INSERT INTO chunks VALUES('ev_o','art_old','default','old text',1,1,NULL,?)", (digest("old text"),))
    report = _store(data_root).bring_up_to_files()
    assert set(report["exported"]) == {"artifact:art_old", "project:default"}
    assert "old text" in (_materials(data_root) / "materials" / "art_old.jsonl").read_text(encoding="utf-8")


def test_a_file_that_cannot_be_read_deletes_nothing(data_root):
    store = _store(data_root)
    store.put("project", "project_a", "project_a", {"name": "A", "vault": None, "index_epoch": 0})
    (path,) = [p for p in _project_files(data_root) if p.parent.name.endswith("] A")]
    path.write_text("{ broken by hand", encoding="utf-8")
    report = _store(data_root).bring_up_to_files()
    assert report["removed"] == [] and report["problems"] == [f"PROJECT_FILE_INVALID:{_store(data_root).files.relative(path)}"]
    assert report["unread"] == ["project:project_a"] and report["exported"] == []
    assert store.get("project", "project_a")["name"] == "A"
    assert path.read_text(encoding="utf-8") == "{ broken by hand"  # not overwritten from the row


def test_a_deletion_kept_as_a_line_is_finished_at_start(data_root):
    store = _store(data_root)
    _material(store, "art_1", chunks=["ev_1"])
    _material(store, "art_2", chunks=["ev_2"])
    row = store.get("artifact", "art_2")
    # Store.delete wrote the deletion line, then the program stopped before the commit.
    store.files.write_files([Entry("artifact", "art_2", "default", None, row["revision"], "2026-11-28T09:00:00+00:00")])
    report = _store(data_root).bring_up_to_files()
    assert report["removed"] == ["artifact:art_2"] and report["exported"] == []
    assert store.get("artifact", "art_2") is None and store.get("artifact", "art_1") is not None
    assert store.rebuild_from_files()["records"]["artifact"] == 1


def test_a_kind_may_ask_the_transaction_whether_a_record_is_kept(data_root):
    from memorive.platform.records.datafiles import DataFiles
    from memorive.research.workspace.file_kinds import kinds

    class Child(_Notes):
        kind = "child"

        def keeps(self, files, body=None):
            row = files.transaction.execute("SELECT body FROM objects WHERE kind='project' AND id=?",
                                            (body["of"],)).fetchone()
            return row is not None and json.loads(row["body"])["name"] != "temporary"

    child = Child()
    child.keeps = lambda body: Child.keeps(child, files, body)
    files = DataFiles(data_root, kinds() + [child])
    store = Store(data_root / "workspace" / "research_workspace", files=files)
    with store.tx() as db:
        store.put("project", "p_temp", "p_temp", {"name": "temporary", "vault": None, "index_epoch": 0}, db=db)
        store.put("child", "c1", "p_temp", {"of": "p_temp"}, db=db)
        store.put("child", "c2", "default", {"of": "default"}, db=db)
    assert not (data_root / "notes" / "c1.json").exists() and (data_root / "notes" / "c2.json").exists()
    assert store.bring_up_to_files()["exported"] == []


def test_topic_metadata_weights_connections_notes_and_search_preferences_come_back_after_a_damaged_database(data_root):
    from memorive.research.workspace.file_kinds import ROW_KINDS
    from memorive.research.workspace.rebuild import run, structure
    store = _store(data_root)
    with store.tx() as db:
        store.put("research_topic", "default", "default", {"items": [{"text": "睡眠与记忆", "state": "rejected"}]}, db=db)
        store.put("topic_history", "default:1", "default", {"items": []}, db=db)
        store.put("research_metadata", "default:doc_1", "default", {"title": "Corrected title"}, db=db)
        store.put("research_metadata_history", "default:doc_1:1", "default", {"title": "Corrected title"}, db=db)
        store.put("weight_policy", "global", "", {"recency": 0.3}, db=db)
        store.put("weight_policy_history", "global:1", "", {"recency": 0.3}, db=db)
        store.put("connection", "conn_1", "default", {"provider": "obsidian", "root": "C:/vault"}, db=db)
        store.put("entry_note", "note_1", "default", {"source_sha256": "A" * 64, "text": "只取 B"}, db=db)
        store.put("card_draft", "card_draft_1", "default", {"state": "LEAD", "gaps": [{"code": "summary_only"}]}, db=db)
        store.put("paper_search_preference", "default", "default", {"fields": {"paper_limit": 5}}, db=db)
        store.put("paper_search_preference_change", "default:1", "default",
                  {"fields": {"paper_limit": {"before": None, "after": 5}}}, db=db)
    store.put("research_topic", "default", "default", {"items": [{"text": "睡眠与记忆", "state": "resolved"}]}, expected=1)
    assert (data_root / "global" / "records" / "weight_policy.jsonl").is_file()
    assert (_materials(data_root) / "records" / "research_topic.jsonl").is_file()
    before = [r for r in structure(data_root)["objects"] if r[0] in ROW_KINDS]
    assert len(before) == len(ROW_KINDS)
    database = data_root / "workspace" / "research_workspace" / "research_workspace_v1.sqlite3"
    for leftover in database.parent.glob("research_workspace_v1.sqlite3-*"):
        leftover.unlink()
    database.write_bytes(b"\0" * 100)
    run(data_root)
    assert [r for r in structure(data_root)["objects"] if r[0] in ROW_KINDS] == before
    with store.tx() as db:
        store.delete("connection", "conn_1", db)
    store.rebuild_from_files()
    assert store.get("connection", "conn_1") is None and store.get("research_topic", "default")["revision"] == 2


def test_forgetting_leaves_no_earlier_line_and_cleans_the_copies_kept_aside(data_root):
    import sqlite3
    root = data_root / "workspace" / "research_workspace"
    old = Store(root)
    old.put("memory", "mem_1", "default", {"text": "my secret plan " * 300, "active": True, "scope": "project", "project": "default"})
    old.put("memory", "mem_2", "default", {"text": "another secret " * 300, "active": True, "scope": "project", "project": "default"})
    old.put("research_topic", "default", "default", {"entries": [{"text": "the secret question"}]})
    store = _store(data_root)
    store.bring_up_to_files()
    backup = root / Store.BACKUP_NAME
    damaged = root / "research_workspace_v1.damaged-1.sqlite3"
    damaged.write_bytes(backup.read_bytes())
    broken = root / "research_workspace_v1.damaged-2.sqlite3"
    broken.write_bytes(b"\0" * 64)
    store.put("research_topic", "default", "default", {"entries": [{"text": "the secret question"}, {"text": "more"}]},
              expected=1)
    with store.tx() as db:
        store.forgetting(db)
        store.put("memory", "mem_1", "default", {"text": "", "active": False, "scope": "project", "project": "default"}, db=db)
        store.put("memory", "mem_2", "default", {"text": "", "active": False, "scope": "project", "project": "default"}, db=db)
        store.put("research_topic", "default", "default", {"entries": [{"text": "more"}]}, db=db)
    topic = (_materials(data_root) / "records" / "research_topic.jsonl").read_text(encoding="utf-8")
    assert "secret" not in topic and len(topic.splitlines()) == 1
    for copy in (backup, damaged):
        db = sqlite3.connect(copy)
        try:
            bodies = " ".join(row[0] for row in db.execute("SELECT body FROM objects WHERE kind IN ('memory','research_topic')"))
        finally:
            db.close()
        assert "secret" not in bodies and "more" in bodies
        assert b"secret" not in copy.read_bytes()  # not left in the pages the change freed either
    assert not any(b"secret" in path.read_bytes() for path in root.glob("research_workspace_v1.sqlite3*"))
    assert "COPY_UNREADABLE:research_workspace_v1.damaged-2.sqlite3" in _store(data_root).bring_up_to_files()["problems"]


def test_what_the_start_found_goes_to_the_runtime_log(data_root, monkeypatch):
    import memorive.platform.logs as logs
    written = []
    monkeypatch.setattr(logs, "log", lambda module, event, **options: written.append((module, options["context"])))
    root = data_root / "workspace" / "research_workspace"
    Store(root).put("project", "old_one", "old_one", {"name": "before files", "vault": None, "index_epoch": 0})
    ResearchWorkspace(root, recover=True).close()
    ((module, context),) = written
    assert module == "DataFiles" and "project:old_one" in context["exported"]
    ResearchWorkspace(root, recover=True).close()
    assert len(written) == 1  # a start that finds nothing writes nothing


def test_text_freed_before_the_upgrade_is_gone_after_forgetting(data_root):
    import sqlite3
    root = data_root / "workspace" / "research_workspace"
    Store(root).put("memory", "mem_1", "default", {"text": "draft", "active": True, "scope": "project", "project": "default"})
    # An earlier version rewrote the row many times without zeroing what it freed.
    old = sqlite3.connect(root / "research_workspace_v1.sqlite3")
    for round_ in range(6):
        body = json.dumps({"text": f"old secret version {round_} " * 400, "active": True, "scope": "project", "project": "default"})
        old.execute("UPDATE objects SET body=? WHERE kind='memory' AND id='mem_1'", (body,))
        old.commit()
    old.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    old.close()
    store = _store(data_root)
    store.bring_up_to_files()
    with store.tx() as db:
        store.forgetting(db)
        store.put("memory", "mem_1", "default", {"text": "", "active": False, "scope": "project", "project": "default"}, db=db)
    for path in [*root.glob("research_workspace_v1.sqlite3*"), root / Store.BACKUP_NAME]:
        assert b"old secret" not in path.read_bytes(), path.name


def _two_projects(store):
    with store.tx() as db:
        store.put("project", "project_a", "project_a", {"name": "A", "vault": None, "index_epoch": 5}, db=db)
        store.put("project", "project_b", "project_b", {"name": "B", "vault": None, "index_epoch": 5}, db=db)


def test_a_write_of_several_records_stopped_in_its_middle_is_undone_whole(data_root, monkeypatch):
    import contextlib
    import memorive.platform.records.lines as lines
    store = _store(data_root)
    store.put("project", "project_a", "project_a", {"name": "A", "vault": None, "index_epoch": 0})
    kind = store.files.kinds["project"]
    original, calls = kind.write, []

    def power_lost_at_the_second(files, entry):
        calls.append(entry.id)
        if len(calls) == 2:
            raise KeyboardInterrupt  # the process ends here: nothing is put back
        return original(files, entry)

    monkeypatch.setattr(lines, "undo_on_error", contextlib.nullcontext)
    monkeypatch.setattr(kind, "write", power_lost_at_the_second)
    with pytest.raises(KeyboardInterrupt):
        _two_projects(store)
    monkeypatch.undo()
    report = _store(data_root).bring_up_to_files()
    assert report["undone"] == ["project:project_a", "project:project_b"] and report["restored"] == 0
    assert store.get("project", "project_a")["index_epoch"] == 0 and store.get("project", "project_b") is None
    epochs = {json.loads(p.read_text(encoding="utf-8"))["id"]: json.loads(p.read_text(encoding="utf-8"))["index_epoch"]
              for p in _project_files(data_root)}
    assert epochs.get("project_a") == 0 and "project_b" not in epochs
    assert not list((data_root / "workspace" / "research_workspace" / Store.UNFINISHED).glob("*.json"))


def test_a_write_of_several_records_whose_files_were_all_written_is_taken_whole(data_root, monkeypatch):
    import contextlib
    import memorive.platform.records.lines as lines
    store = _store(data_root)
    write = store.files.write_files

    def written_then_stopped(entries, db=None, **options):
        write(entries, db, **options)
        raise KeyboardInterrupt

    monkeypatch.setattr(lines, "undo_on_error", contextlib.nullcontext)
    monkeypatch.setattr(store.files, "write_files", written_then_stopped)
    with pytest.raises(KeyboardInterrupt):
        _two_projects(store)
    monkeypatch.undo()
    report = _store(data_root).bring_up_to_files()
    assert report["undone"] == [] and report["restored"] == 2
    assert store.get("project", "project_b")["index_epoch"] == 5


def _unfinished_notes(data_root):
    return list((data_root / "workspace" / "research_workspace" / Store.UNFINISHED).glob("*.json"))


def test_a_write_that_failed_and_was_put_back_leaves_no_note(data_root, monkeypatch):
    store = _store(data_root)
    kind = store.files.kinds["project"]
    original, calls = kind.write, []

    def disk_full_at_the_second(files, entry):
        calls.append(entry.id)
        if len(calls) == 2:
            raise OSError("disk full")
        return original(files, entry)

    monkeypatch.setattr(kind, "write", disk_full_at_the_second)
    with pytest.raises(OSError):
        _two_projects(store)
    assert _unfinished_notes(data_root) == []


def _stop_at_the_second_write(store, monkeypatch):
    import contextlib
    import memorive.platform.records.lines as lines
    kind = store.files.kinds["project"]
    original, calls = kind.write, []

    def power_lost_at_the_second(files, entry):
        calls.append(entry.id)
        if len(calls) == 2:
            raise KeyboardInterrupt
        return original(files, entry)

    monkeypatch.setattr(lines, "undo_on_error", contextlib.nullcontext)
    monkeypatch.setattr(kind, "write", power_lost_at_the_second)


def test_a_new_record_of_a_write_undone_loses_its_file(data_root, monkeypatch):
    store = _store(data_root)
    store.put("project", "project_a", "project_a", {"name": "A", "vault": None, "index_epoch": 0})
    _stop_at_the_second_write(store, monkeypatch)
    with pytest.raises(KeyboardInterrupt):
        with store.tx() as db:
            store.put("project", "project_new", "project_new", {"name": "New", "vault": None, "index_epoch": 1}, db=db)
            store.put("project", "project_a", "project_a", {"name": "A", "vault": None, "index_epoch": 9}, db=db)
    monkeypatch.undo()
    report = _store(data_root).bring_up_to_files()
    assert report["undone"] == ["project:project_a", "project:project_new"]
    assert store.get("project", "project_new") is None
    assert not any(json.loads(p.read_text(encoding="utf-8"))["id"] == "project_new" for p in _project_files(data_root))
    again = _store(data_root)
    assert again.bring_up_to_files()["undone"] == [] and again.get("project", "project_new") is None
    assert _unfinished_notes(data_root) == []


def test_a_write_a_kind_cannot_undo_keeps_the_workspace_open(data_root, monkeypatch):
    store = _store(data_root)
    store.put("project", "project_a", "project_a", {"name": "A", "vault": None, "index_epoch": 0})
    _stop_at_the_second_write(store, monkeypatch)
    with pytest.raises(KeyboardInterrupt):
        with store.tx() as db:
            store.put("project", "project_new", "project_new", {"name": "New", "vault": None, "index_epoch": 1}, db=db)
            store.put("project", "project_a", "project_a", {"name": "A", "vault": None, "index_epoch": 9}, db=db)
    monkeypatch.undo()
    later = _store(data_root)

    def cannot(files, entry):
        raise ValueError("KIND_CANNOT_DELETE")

    monkeypatch.setattr(later.files.kinds["project"], "remove", cannot)
    report = later.bring_up_to_files()
    assert any(p.startswith("UNFINISHED_WRITE_NOT_UNDONE:") for p in report["problems"])
    assert later.get("project", "project_new") is None and later.get("project", "project_a")["index_epoch"] == 0
    assert len(_unfinished_notes(data_root)) == 1


def _hold_shut(path):
    """Open the file the way another program can: no sharing, so this process cannot read it either."""
    import ctypes
    kernel = ctypes.windll.kernel32
    kernel.CreateFileW.restype = ctypes.c_void_p
    handle = kernel.CreateFileW(str(path), 0x80000000, 0, None, 3, 0, None)
    assert handle not in (None, ctypes.c_void_p(-1).value)
    return lambda: kernel.CloseHandle(ctypes.c_void_p(handle))


def _update_a_then_stop_before_the_new_one(store, monkeypatch):
    """project_a goes from 0 to 9 and project_new is made in one write; the process ends after project_a's file."""
    store.put("project", "project_a", "project_a", {"name": "A", "vault": None, "index_epoch": 0})
    _stop_at_the_second_write(store, monkeypatch)
    with pytest.raises(KeyboardInterrupt):
        with store.tx() as db:
            store.put("project", "project_a", "project_a", {"name": "A", "vault": None, "index_epoch": 9}, db=db)
            store.put("project", "project_new", "project_new", {"name": "New", "vault": None, "index_epoch": 1}, db=db)
    monkeypatch.undo()


def _epochs_in_files(data_root):
    return {json.loads(p.read_text(encoding="utf-8"))["id"]: json.loads(p.read_text(encoding="utf-8"))["index_epoch"]
            for p in _project_files(data_root)}


@pytest.mark.skipif(not hasattr(__import__("ctypes"), "windll"), reason="holds a file shut the Windows way")
def test_a_start_that_cannot_read_a_note_takes_no_half_write_and_keeps_a_later_change(data_root, monkeypatch):
    _update_a_then_stop_before_the_new_one(_store(data_root), monkeypatch)
    (note,) = _unfinished_notes(data_root)
    release = _hold_shut(note)
    try:
        held = _store(data_root)
        report = held.bring_up_to_files()
        assert any(p.startswith("UNFINISHED_WRITE_NOT_READ:") for p in report["problems"])
        assert held.get("project", "project_a")["index_epoch"] == 0  # the half write is not taken
        held.put("project", "project_a", "project_a", {"name": "A", "vault": None, "index_epoch": 3})  # the user goes on
    finally:
        release()
    later = _store(data_root)
    assert later.bring_up_to_files()["undone"] == ["project:project_a", "project:project_new"]
    assert later.get("project", "project_a")["index_epoch"] == 3 and later.get("project", "project_new") is None
    assert _epochs_in_files(data_root) == {"default": 0, "project_a": 3}
    assert _unfinished_notes(data_root) == []


@pytest.mark.skipif(not hasattr(__import__("ctypes"), "windll"), reason="holds a file shut the Windows way")
def test_a_deleted_database_and_a_note_that_cannot_be_read_open_nothing_and_change_no_file(data_root, monkeypatch):
    _update_a_then_stop_before_the_new_one(_store(data_root), monkeypatch)
    for path in (data_root / "workspace" / "research_workspace").glob("research_workspace_v1.sqlite3*"):
        path.unlink()
    files_before = {p: p.read_bytes() for p in (data_root / "projects").rglob("*") if p.is_file()}
    (note,) = _unfinished_notes(data_root)
    release = _hold_shut(note)
    try:
        with pytest.raises(ValueError, match="UNFINISHED_WRITE_NOT_READ"):
            _store(data_root)
    finally:
        release()
    assert {p: p.read_bytes() for p in (data_root / "projects").rglob("*") if p.is_file()} == files_before
    store = _store(data_root)  # the note can be read now
    assert store.get("project", "project_a")["index_epoch"] == 9  # projects keep no earlier version to go back to
    assert any(p.endswith(":NO_EARLIER_VERSION") for p in store.bring_up_to_files()["problems"])


def test_a_deleted_database_takes_the_version_from_before_a_stopped_write_where_files_keep_one(data_root, monkeypatch):
    _update_a_then_stop_before_the_new_one(_store(data_root), monkeypatch)
    for path in (data_root / "workspace" / "research_workspace").glob("research_workspace_v1.sqlite3*"):
        path.unlink()

    def before(files, identity, project, revision):
        # As a kind with a history of lines answers: the version of project_a written before this write.
        if identity == "project_a":
            return Entry("project", "project_a", "project_a", {"name": "A", "vault": None, "index_epoch": 0},
                         revision - 1, "2026-11-28T00:00:00Z")
        return None

    monkeypatch.setattr(type(data_files(data_root / "workspace" / "research_workspace").kinds["project"]),
                        "before", staticmethod(before), raising=False)
    store = _store(data_root)
    assert store.bring_up_to_files()["undone"] == ["project:project_a", "project:project_new"]
    assert store.get("project", "project_a")["index_epoch"] == 0 and store.get("project", "project_new") is None
    assert _epochs_in_files(data_root) == {"default": 0, "project_a": 0}
    assert _unfinished_notes(data_root) == []
    assert _store(data_root).bring_up_to_files()["undone"] == []  # said once, by the start that undid it


_OLD_MEMORY = {"text": "Old note: report in Celsius.", "scope": "project", "project": "default", "active": True,
               "confirmed_by": "user", "kind": "preference_or_project_context", "created_at": "2026-10-01T00:00:00Z"}


def _memories(workspace):
    return sorted(m["text"] for m in workspace.store.list("memory", "default"))


def test_an_agent_that_opens_research_data_from_before_files_first_keeps_it_and_its_own_write(data_root):
    root = data_root / "workspace" / "research_workspace"
    Store(root).put("memory", "mem_old", "default", dict(_OLD_MEMORY))  # the database alone, as before files
    agent = ResearchWorkspace(root, catalog=lambda: [])  # how the agent entry opens it: recover off
    agent.memory_save("New note from an agent after the update.")
    agent.close()
    for path in root.glob("research_workspace_v1.sqlite3*"):
        path.unlink()  # the guide calls the database an index
    desktop = ResearchWorkspace(root, catalog=lambda: [], recover=True)
    try:
        assert _memories(desktop) == ["New note from an agent after the update.", "Old note: report in Celsius."]
    finally:
        desktop.close()


def test_a_check_of_a_folder_whose_database_was_deleted_makes_no_database(data_root):
    from memorive.research.workspace.rebuild import run
    root = data_root / "workspace" / "research_workspace"
    _store(data_root).put("project", "project_a", "project_a", {"name": "A", "vault": None, "index_epoch": 0})
    for path in root.glob("research_workspace_v1.sqlite3*"):
        path.unlink()
    found = run(data_root, check=True)
    assert found["records"] == {"project": 2} and "WORKSPACE_DATABASE_MISSING" in found["problems"]
    assert not list(root.glob("research_workspace_v1.sqlite3*"))
    assert "project" in found["covers"] and "work" in found["covers"]


def test_the_page_of_where_a_project_stands_comes_back_after_a_rebuild_and_a_start(data_root):
    from memorive.research.workspace.rebuild import run
    from memorive.research.workspace.work_memory import WorkMemory
    root = data_root / "workspace" / "research_workspace"
    ws = ResearchWorkspace(root, catalog=lambda: [], recover=True)
    WorkMemory(ws).update("default", {"client_id": "dev_claude", "name": "Claude"}, name="Peak at 3.2 min missing",
                          next_step="Run the blank again")
    ws.close()
    (page,) = (data_root / "projects").glob("*/STATE.md")
    page.unlink()
    run(data_root)
    assert "Peak at 3.2 min missing" in page.read_text(encoding="utf-8")
    page.unlink()
    ResearchWorkspace(root, catalog=lambda: [], recover=True).close()
    assert "Peak at 3.2 min missing" in page.read_text(encoding="utf-8")


def test_an_excerpt_whose_text_was_changed_by_hand_is_not_taken_and_is_reported(data_root):
    from memorive.research.workspace.rebuild import run
    store = _store(data_root)
    _material(store, "art_1", chunks=["ev_1", "ev_2"])
    excerpts = _materials(data_root) / "materials" / "art_1.jsonl"
    head, first, *rest = excerpts.read_text(encoding="utf-8").splitlines()
    edited = json.loads(first)
    edited["text"] = "text the paper never said"
    excerpts.write_text("".join(line + chr(10) for line in [head, json.dumps(edited)] + rest), encoding="utf-8")
    report = run(data_root)
    assert any(p.startswith("EXCERPT_NOT_TAKEN:") and p.endswith(":ev_1") for p in report["problems"])
    with store.read() as db:
        assert [r["id"] for r in db.execute("SELECT id FROM chunks WHERE artifact_id='art_1' ORDER BY id")] == ["ev_2"]


@pytest.mark.skipif(not hasattr(__import__("ctypes"), "windll"), reason="holds a file shut the Windows way")
def test_a_file_another_program_holds_shut_is_reported_and_the_workspace_opens(data_root):
    from memorive.research.workspace.work_memory import WorkMemory
    root = data_root / "workspace" / "research_workspace"
    ws = ResearchWorkspace(root, catalog=lambda: [], recover=True)
    WorkMemory(ws).update("default", {"client_id": "dev_claude", "name": "Claude"}, name="Peak at 3.2 min missing")
    ws.close()
    (works,) = (data_root / "projects").glob("*/work/works.jsonl")
    release = _hold_shut(works)
    try:
        opened = ResearchWorkspace(root, catalog=lambda: [], recover=True)
        problems = opened.files_report["problems"]
        names = [w["name"] for p in WorkMemory(opened).works(["default"])["projects"] for w in p["works"]]
        opened.close()
    finally:
        release()
    assert any(p.startswith("FILE_NOT_READ:work:") for p in problems)
    assert names == ["Peak at 3.2 min missing"]  # the database still has it


def test_a_working_memory_line_a_later_version_wrote_is_read_reported_and_not_written_over(data_root):
    from memorive.research.workspace.work_memory import WorkMemory
    root = data_root / "workspace" / "research_workspace"
    by = {"client_id": "dev_claude", "name": "Claude"}
    ws = ResearchWorkspace(root, catalog=lambda: [], recover=True)
    made = WorkMemory(ws).update("default", by, name="Peak at 3.2 min missing")
    ws.close()
    (works,) = (data_root / "projects").glob("*/work/works.jsonl")
    last = json.loads(works.read_text(encoding="utf-8").splitlines()[-1])
    later = dict(last, schema=99, revision=last["revision"] + 1, future_field="kept by the later version")
    with works.open("a", encoding="utf-8", newline="") as stream:
        stream.write(json.dumps(later, ensure_ascii=False) + chr(10))
    text = works.read_bytes()
    opened = ResearchWorkspace(root, catalog=lambda: [], recover=True)
    try:
        assert any("SCHEMA_NEWER" in p for p in opened.files_report["problems"])
        names = [w["name"] for p in WorkMemory(opened).works(["default"])["projects"] for w in p["works"]]
        assert names == ["Peak at 3.2 min missing"]  # read as it is
        with pytest.raises(ValueError, match="RECORD_SCHEMA_NEWER"):
            WorkMemory(opened).update("default", by, work_id=made["work"]["work_id"], version=made["work"]["version"],
                                      next_step="Run the blank again")
    finally:
        opened.close()
    assert works.read_bytes() == text


def test_a_material_whose_new_excerpts_were_not_written_stays_with_its_old_ones(data_root, monkeypatch):
    import contextlib
    import memorive.platform.records.lines as lines
    import memorive.research.workspace.artifact_files as artifact_files
    store = _store(data_root)
    _material(store, "art_1", chunks=["ev_old"])
    before = store.get("artifact", "art_1")

    def killed(path, data, **options):
        raise KeyboardInterrupt  # the process ends after the material's line, before its excerpts

    monkeypatch.setattr(lines, "undo_on_error", contextlib.nullcontext)
    monkeypatch.setattr(artifact_files, "write_atomic", killed)
    with pytest.raises(KeyboardInterrupt):
        with store.tx() as db:
            store.put("artifact", "art_1", "default", dict(before, title="re-indexed", content_hash="h2"), db=db)
            db.execute("DELETE FROM chunks WHERE artifact_id='art_1'")
            db.execute("INSERT INTO chunks VALUES('ev_new','art_1','default','new text',1,2,NULL,'x')")
    monkeypatch.undo()
    folder = _materials(data_root)
    assert len((folder / "materials.jsonl").read_text(encoding="utf-8").splitlines()) == 2  # the new line is there
    again = _store(data_root)
    again.bring_up_to_files()
    assert again.get("artifact", "art_1")["title"] == "art_1"
    again.rebuild_from_files()
    assert again.get("artifact", "art_1")["title"] == "art_1"
    with again.read() as db:
        assert [r[0] for r in db.execute("SELECT id FROM chunks WHERE artifact_id='art_1'")] == ["ev_old"]
    _material(again, "art_1", chunks=["ev_new"])  # indexed again, this time to the end
    again.rebuild_from_files()
    with again.read() as db:
        assert [r[0] for r in db.execute("SELECT id FROM chunks WHERE artifact_id='art_1'")] == ["ev_new"]


def test_pages_made_again_from_the_files_say_which_records_rest_on_excerpts_that_changed(data_root, monkeypatch):
    import memorive.research.workspace.work_files as work_files
    from memorive.research.workspace.work_memory import WorkMemory
    root = data_root / "workspace" / "research_workspace"
    ws = ResearchWorkspace(root, catalog=lambda: [], recover=True)
    try:
        # The workspace gives the data files its check of excerpts once its search is made.
        assert ws.store.files.evidence_state.__self__.__class__ is WorkMemory
        WorkMemory(ws).update("default", {"client_id": "dev_claude", "name": "Claude"}, name="Peak at 3.2 min missing")
        made = []
        monkeypatch.setattr(work_files, "write_state", lambda folder, works, records, evidence_state=None, project=None:
                            made.append((project, evidence_state)))
        ws.store.files.kinds["work"].refresh(ws.store.files, True)
        assert made == [("default", ws.store.files.evidence_state)]
    finally:
        ws.close()
    # A rebuild from the command line, with no workspace open, checks the excerpts the same way.
    from memorive.research.workspace.rebuild import run
    made.clear()
    run(data_root)
    ((project, check),) = made
    assert project == "default" and check.__self__.__class__ is WorkMemory
