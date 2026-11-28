"""The register of storage locations kept in library/locations.json (platform/folders/storage.py, DATA_FILES.md).

Every write of the register writes the file whole before it commits; the desktop service's start makes the database
as the file says, so a lost storage.sqlite3 comes back, and a register an earlier version kept alone is exported.
"""
from __future__ import annotations

from contextlib import closing
import json
import sqlite3

import pytest

from memorive.platform.folders import storage
from memorive.platform.folders.storage import StorageLocations


@pytest.fixture
def paths(tmp_path):
    return tmp_path / "data" / "core_jobs" / "storage.sqlite3", tmp_path / "data" / "library" / "locations.json"


def _register(paths, listed=True):
    database, listing = paths
    return StorageLocations(lambda: database, (lambda: listing) if listed else None)


def _drive(tmp_path, name):
    folder = tmp_path / name
    folder.mkdir()
    return folder


def _tables(database):
    with closing(sqlite3.connect(database)) as db:
        return {t: sorted(db.execute(f"SELECT * FROM {t}")) for t in ("locations", "choices", "papers", "products", "cleanups")}


def test_each_change_of_the_register_is_in_the_file(paths, tmp_path):
    register = _register(paths)
    first = register.add(_drive(tmp_path, "D"))
    register.rename(first.id, "Second drive")
    register.set_default(first.id)
    with register.writing() as db:
        db.execute("INSERT INTO products VALUES('job_1', ?, ?, 2048)", ("a" * 64, first.id))

    listed = json.loads(paths[1].read_text(encoding="utf-8"))
    assert listed["locations"] == [{"id": first.id, "name": "Second drive", "path": str(first.path), "removed": False}]
    assert listed["choices"] == {"default": first.id}
    assert listed["products"] == {"job_1": {"sha256": "a" * 64, "location": first.id, "bytes": 2048}}


def test_a_lost_database_comes_back_from_the_file(paths, tmp_path):
    register = _register(paths)
    first = register.add(_drive(tmp_path, "D"))
    second = register.add(_drive(tmp_path, "E"))
    register.set_default(second.id)
    register.remove(first.id)
    before = _tables(paths[0])
    paths[0].unlink()

    again = _register(paths)
    assert again.bring_up_to_file() == "restored"
    assert _tables(paths[0]) == before
    assert [l.id for l in again.register().locations.values()] == [second.id]


def test_a_write_whose_file_fails_changes_neither(paths, tmp_path, monkeypatch):
    register = _register(paths)
    first = register.add(_drive(tmp_path, "D"))
    file_before, tables_before = paths[1].read_bytes(), _tables(paths[0])

    def full(path, data, **kw):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(storage, "write_atomic", full)
    with pytest.raises(OSError):
        register.rename(first.id, "Never")
    assert paths[1].read_bytes() == file_before and _tables(paths[0]) == tables_before


def test_a_file_written_before_a_crash_brings_the_database_up(paths, tmp_path):
    register = _register(paths)
    first = register.add(_drive(tmp_path, "D"))
    listed = json.loads(paths[1].read_text(encoding="utf-8"))
    listed["locations"][0]["name"] = "Renamed before the crash"  # the file was written, the commit never came
    paths[1].write_text(json.dumps(listed), encoding="utf-8")

    assert _register(paths).bring_up_to_file() == "restored"
    assert _register(paths).register().locations[first.id].name == "Renamed before the crash"
    assert _register(paths).bring_up_to_file() == "same"


def test_a_register_from_before_the_file_is_exported_once(paths, tmp_path):
    old = _register(paths, listed=False)
    first = old.add(_drive(tmp_path, "D"))
    assert not paths[1].exists()

    assert _register(paths).bring_up_to_file() == "exported"
    assert json.loads(paths[1].read_text(encoding="utf-8"))["locations"][0]["id"] == first.id
    written = paths[1].read_bytes()
    assert _register(paths).bring_up_to_file() == "same" and paths[1].read_bytes() == written


def test_nothing_is_made_while_no_location_was_ever_added(paths):
    assert _register(paths).bring_up_to_file() == "same"
    assert not paths[0].exists() and not paths[1].exists()


def test_an_unreadable_file_is_left_and_the_database_used(paths, tmp_path):
    register = _register(paths)
    first = register.add(_drive(tmp_path, "D"))
    paths[1].write_text("{not json", encoding="utf-8")
    assert _register(paths).bring_up_to_file() == "unreadable"
    assert paths[1].read_text(encoding="utf-8") == "{not json"
    assert first.id in _register(paths).register().locations


def test_a_file_that_reads_but_holds_no_register_is_left_and_the_database_used(paths, tmp_path):
    register = _register(paths)
    first = register.add(_drive(tmp_path, "D"))
    tables = _tables(paths[0])
    listed = json.loads(paths[1].read_text(encoding="utf-8"))
    del listed["moving"]
    listed["locations"].append(dict(listed["locations"][0], name="the same id again"))
    paths[1].write_text(json.dumps(listed), encoding="utf-8")
    text = paths[1].read_text(encoding="utf-8")

    assert _register(paths).bring_up_to_file() == "unreadable"
    assert paths[1].read_text(encoding="utf-8") == text and _tables(paths[0]) == tables
    assert first.id in _register(paths).register().locations


def test_a_file_that_names_products_not_there_is_not_taken(paths, tmp_path):
    register = _register(paths)
    first = register.add(_drive(tmp_path, "D"))
    listed = json.loads(paths[1].read_text(encoding="utf-8"))
    listed["products"]["job-1"] = {"sha256": "A" * 64, "location": first.id, "bytes": 10}  # no folder job-1 on D
    paths[1].write_text(json.dumps(listed), encoding="utf-8")

    assert _register(paths).bring_up_to_file() == "products_not_there"
    assert _register(paths).register().products == {}


def test_a_file_a_later_version_wrote_is_left_as_it_is_and_not_rewritten(paths, tmp_path):
    register = _register(paths)
    first = register.add(_drive(tmp_path, "D"))
    tables = _tables(paths[0])
    listed = json.loads(paths[1].read_text(encoding="utf-8"))
    listed.update(schema=2, quota={"D": 100})  # what a later version may keep that this one does not know
    listed["locations"][0]["drive_serial"] = "1234-ABCD"
    paths[1].write_text(json.dumps(listed), encoding="utf-8")
    text = paths[1].read_text(encoding="utf-8")

    again = _register(paths)
    assert again.bring_up_to_file() == "newer"
    with pytest.raises(ValueError, match="STORAGE_LOCATIONS_FILE_NEWER"):
        again.rename(first.id, "Renamed here")
    with pytest.raises(ValueError, match="STORAGE_LOCATIONS_FILE_NEWER"):  # not taken for a file left ahead
        again.add(_drive(tmp_path, "E"))
    assert paths[1].read_text(encoding="utf-8") == text and _tables(paths[0]) == tables
