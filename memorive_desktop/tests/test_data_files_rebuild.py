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
from memorive.research.workspace.store import Store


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
    assert report == {"records": {"project": 3}, "duplicates": [], "problems": []}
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
    from memorive.research.workspace.file_kinds import kinds
    from memorive.platform.records.datafiles import DataFiles

    class Notes:
        kind = "memory"

        def __init__(self, projects):
            self.projects = projects

        def write(self, files, entry):
            path = self.projects.folder(files, entry.project, None) / "memory.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"id": entry.id}), encoding="utf-8")
            return path

        def remove(self, files, entry):
            pass

        def read(self, files):
            return []

    root = data_root / "workspace" / "research_workspace"
    old = Store(root)
    old.put("project", "project_a", "project_a", {"name": "Named", "vault": None, "index_epoch": 0})
    old.put("memory", "mem_1", "project_a", {"text": "SI units", "active": True})
    registered = kinds()
    registered.append(Notes(registered[0]))
    Store(root, files=DataFiles(data_root, registered)).bring_up_to_files()
    folders = [p.name for p in (data_root / "projects").iterdir()]
    assert any(name.endswith("] Named") for name in folders)
    assert not any(name.endswith("] project_a") for name in folders)
