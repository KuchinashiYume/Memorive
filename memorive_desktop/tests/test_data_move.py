"""Moving the data folder of an installation: the copy, the records that say where the data is, and what may take it.

Whatever is interrupted, there is one data folder the program opens, and no file is lost.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import stat
from types import SimpleNamespace

import pytest

import product_identity
import update_startup
from active_place import active_place
from data_move import check, copying, record, switch
from memorive.documents.storage import files as storage_files
from memorive.platform.windows_paths import windows_io_path
from test_active_place import OWNER, installed, save, short_folder  # noqa: F401 (fixtures)

pytestmark = pytest.mark.skipif(os.name != "nt", reason="installations are on Windows")
STATE = Path("localappdata/Memorive/desktop-review/state")


def content(folder):
    """Every file of a folder and what is in it, every folder, whatever the length of their paths."""
    root = windows_io_path(folder)
    found = {}
    for parent, folders, names in os.walk(root):
        for name in folders:
            found[Path(parent, name).relative_to(root).as_posix() + "/"] = None
        for name in names:
            found[Path(parent, name).relative_to(root).as_posix()] = Path(parent, name).read_bytes()
    return found


# ── the copy ──

@pytest.fixture
def data(tmp_path):
    folder = tmp_path / "Data"
    long = "[DOC_0123456789ABCDEF] " + "long title " * 8
    for name, value in {"data-owner.json": b"{}", "workspace/a.txt": b"a", "workspace/empty.txt": b"", "论文/[卡片] 研究.md": "研究".encode(),
                        f"deep/{long}/{long}/{long}/paper.pdf": b"%PDF", "localappdata/temp/kept.txt": b"not the temporary folder",
                        "temp/scratch.bin": b"left out", ".memorive-update.lock": b"", "installer-directory-roles.json": b"{}"}.items():
        file = windows_io_path(folder / name)
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(value)
    (folder / "workspace/empty folder").mkdir()
    (folder / "workspace/a.txt").chmod(stat.S_IREAD)
    yield folder
    (folder / "workspace/a.txt").chmod(stat.S_IWRITE)


def belongs(folder):
    return {name: value for name, value in content(folder).items()
            if not name.startswith("temp/") and name not in (".memorive-update.lock", "installer-directory-roles.json")}


def test_everything_that_belongs_to_the_data_is_copied(data, tmp_path):
    before, done = content(data), []
    copying.copy_data(data, tmp_path / "there", done.append)
    assert content(tmp_path / "there") == belongs(data) and content(data) == before
    assert sum(done) == sum(len(value) for value in belongs(data).values() if value is not None)
    assert (tmp_path / "there/workspace/a.txt").stat().st_mtime_ns == (data / "workspace/a.txt").stat().st_mtime_ns


@pytest.mark.parametrize("after", range(7))
def test_an_interrupted_copy_goes_on_where_it_was(data, tmp_path, monkeypatch, after):
    class Interrupted(BaseException):
        pass

    calls = []

    def copied(size):
        calls.append(size)
        if len(calls) > after:
            raise Interrupted

    try:
        copying.copy_data(data, tmp_path / "there", copied)
    except Interrupted:
        pass
    (tmp_path / "there/half.txt.12345678.moving").write_bytes(b"left by the interruption")
    whole, again = set(content(tmp_path / "there")), []
    monkeypatch.setattr(copying, "copy_file", lambda source, target, copied: again.append(target.name) or
                        storage_files.copy_file(source, target, copied=copied))
    copying.copy_data(data, tmp_path / "there", lambda size: None)
    assert content(tmp_path / "there") == belongs(data)
    assert not {Path(name).name for name in whole if not name.endswith(("/", ".moving"))} & set(again)


def test_a_wrong_file_of_an_earlier_attempt_is_not_taken(data, tmp_path):
    for name, value in {"workspace/a.txt": b"b", "论文/[卡片] 研究.md": b"other length", "not of the data.txt": b"x"}.items():
        (tmp_path / "there" / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "there" / name).write_bytes(value)
    copying.copy_data(data, tmp_path / "there", lambda size: None)
    assert content(tmp_path / "there") == belongs(data)


def test_a_file_that_goes_away_before_it_is_copied_stops_the_copy(data, tmp_path, monkeypatch):
    real = copying.tree

    def tree(folder):
        found = real(folder)
        (data / "论文/[卡片] 研究.md").unlink(missing_ok=True)
        return found

    monkeypatch.setattr(copying, "tree", tree)
    with pytest.raises(FileNotFoundError):
        copying.copy_data(data, tmp_path / "there", lambda size: None)


def test_a_change_after_the_copy_is_seen(data, tmp_path, monkeypatch):
    copies, real = [], storage_files.copy_file

    def copy_file(source, target, copied):
        copies.append(target.name)
        result = real(source, target, copied=copied)
        if target.name == "paper.pdf":
            (data / "workspace/empty.txt").write_bytes(b"written meanwhile")
            (data / "workspace/new.txt").write_bytes(b"new")
        return result

    monkeypatch.setattr(copying, "copy_file", copy_file)
    copying.copy_data(data, tmp_path / "there", lambda size: None)
    assert content(tmp_path / "there") == belongs(data)
    assert "new.txt" in copies and (tmp_path / "there/workspace/empty.txt").read_bytes() == b"written meanwhile"


def test_data_that_never_is_at_rest_is_not_moved(data, tmp_path, monkeypatch):
    real, times = storage_files.copy_file, iter(range(1, 100))

    def copy_file(source, target, copied):
        result = real(source, target, copied=copied)
        (data / "workspace/empty.txt").write_bytes(b"x" * next(times))
        return result

    monkeypatch.setattr(copying, "copy_file", copy_file)
    with pytest.raises(copying.DataMoveError, match="DATA_MOVE_SOURCE_CHANGED"):
        copying.copy_data(data, tmp_path / "there", lambda size: None)


def test_a_copy_that_differs_is_not_taken(data, tmp_path, monkeypatch):
    monkeypatch.setattr(storage_files, "sha256_of", lambda file: "another")
    with pytest.raises(ValueError, match="STORAGE_COPY_DIFFERS"):
        copying.copy_data(data, tmp_path / "there", lambda size: None)


def test_data_that_cannot_be_listed_is_not_taken_for_empty(data, tmp_path):
    with pytest.raises(OSError):
        copying.copy_data(tmp_path / "no such folder", tmp_path / "there", lambda size: None)


def test_a_link_in_the_data_stops_the_copy(data, tmp_path):
    import _winapi
    (tmp_path / "elsewhere").mkdir()
    _winapi.CreateJunction(str(tmp_path / "elsewhere"), str(data / "workspace/link"))
    with pytest.raises(copying.DataMoveError, match="DATA_MOVE_LINK_IN_DATA") as error:
        copying.copy_data(data, tmp_path / "there", lambda size: None)
    assert error.value.detail == "workspace/link"


# ── the records ──

@pytest.fixture
def installation(installed, short_folder, monkeypatch):
    """An installation that was updated once, its data copied to the new place, and the move at COPIED."""
    program, old = installed.program, installed.data
    version = installed.exe.parents[1]
    save(old / STATE / "private-profile-selection.json", {"state_root": str(old / STATE / "private-profiles/x"), "backup_root": None})
    save(old / "installer-default-language.json", {"owner": OWNER, "data_root": str(old), "language": "ja-JP"})
    save(program / "updates/binding.json", {
        "schema": "MemoriveUpdateBinding-v1", "program_root": str(program), "data_root": str(old), "state_root": str(old / STATE),
        "source_app": str(installed.exe.parent), "source_files": [{"path": "Memorive.exe"}]})
    save(program / "updates/active-profile.json", {
        "schema": "MemoriveActiveUpdateProfile-v1", "program_root": str(program), "data_root": str(old), "state_root": str(old / STATE),
        "package_id": product_identity.BINDING["package_id"], "operation_id": "op-1", "version": str(version)})
    save(program / "updates/op-1/transaction.json", {"stage": "COMPLETE", "target_package_id": product_identity.BINDING["package_id"],
                                                     "previous": {"data_root": str(old)}})
    save(program / "versions/v0/version-state.json", {"data_root": str(old), "webview_root": json.loads(
        (program / "current.json").read_text("utf-8"))["webview_root"]})
    new = short_folder / "other drive" / "Memorive-Data"
    copying.copy_data(old, new, lambda size: None)
    record.begin(program, old, new)
    record.advance(program, record.COPYING)
    record.advance(program, record.COPIED)
    return SimpleNamespace(program=program, exe=installed.exe, old=old, new=new)


def opened(installation):
    """The data folder the program opens, as the real checks of a start find it, or what stops it."""
    try:
        place = active_place(installation.exe)
        binding = product_identity._binding_json(place.updates / "binding.json")
        data, profile = update_startup._bound_data(place, binding)
        active = update_startup._activated(place, binding, data, profile)
        assert Path(active["data_root"]) == data and Path(active["state_root"]) == profile == data / STATE
        assert product_identity.installed_environment(str(installation.exe), {}) == data == product_identity.data_root(place)
        return data
    except ValueError as error:
        return str(error)


def records(installation):
    """Those in the program folder; a start of an updated program notes that it opened the data for writing."""
    return {path: path.read_bytes() for path in installation.program.rglob("*.json") if path.name not in (record.FILE, "writes-opened.json")}


def test_a_switch_changes_every_record_and_nothing_else(installation):
    before = records(installation)
    assert opened(installation) == installation.old
    switch.switch(installation.program)
    assert opened(installation) == installation.new
    changed = {path.relative_to(installation.program).as_posix() for path, value in records(installation).items() if value != before[path]}
    assert changed == {"current.json", "versions/v1/version-state.json", "versions/v0/version-state.json", "updates/binding.json",
                       "updates/active-profile.json"}
    current = json.loads((installation.program / "current.json").read_text("utf-8"))
    assert current["program_root"] == str(installation.program) and current["data_root"] == str(installation.new)
    binding = json.loads((installation.program / "updates/binding.json").read_text("utf-8"))
    assert binding["source_files"] == [{"path": "Memorive.exe"}] and binding["source_app"] == str(installation.exe.parent)
    selection = json.loads((installation.new / STATE / "private-profile-selection.json").read_text("utf-8"))
    assert selection == {"state_root": str(installation.new / STATE / "private-profiles/x"), "backup_root": None}
    assert record.former_data(installation.program) == [installation.old]


class Interrupted(BaseException):
    pass


def interrupted(monkeypatch, function, after):
    """Run it until the power goes after so many records were written; returns whether it went."""
    real, written = switch.write, []

    def write(path, value):
        if len(written) == after:
            raise Interrupted
        real(path, value)
        written.append(path)

    with monkeypatch.context() as patch:
        patch.setattr(switch, "write", write)
        patch.setattr(record, "write", write)
        try:
            function()
            return False
        except Interrupted:
            return True


@pytest.mark.parametrize("after", range(11))
def test_an_interrupted_switch_is_finished_at_the_next_start(installation, monkeypatch, after):
    went = interrupted(monkeypatch, lambda: switch.switch(installation.program), after)
    assert went == (after < 10)
    # A start that did not finish it first would open the one or the other, or stop: never a mixture.
    assert opened(installation) == (
        installation.old if after < 6 else "INSTALL_PROFILE_VERSION_DATA_MISMATCH" if after < 7 else
        "UPDATE_ACTIVE_VERSION_MISMATCH" if after < 9 else installation.new)
    switch.finish_interrupted(installation.program)
    switch.finish_interrupted(installation.program)
    assert opened(installation) == (installation.old if after == 0 else installation.new)
    assert record.former_data(installation.program) == ([] if after == 0 else [installation.old])
    assert content(installation.old)["data-owner.json"] != content(installation.new)["data-owner.json"] or after == 0


@pytest.mark.parametrize("after", range(8))
def test_a_move_is_undone_as_long_as_the_program_was_not_seen(installation, monkeypatch, after):
    def said(values):
        return {path: json.loads(value) for path, value in values.items()}
    before = said(records(installation))
    switch.switch(installation.program)
    went = interrupted(monkeypatch, lambda: switch.undo(installation.program), after)
    assert went == (after < 7)
    switch.finish_interrupted(installation.program)
    if after == 0:  # it did not even begin
        assert opened(installation) == installation.new
        return
    assert opened(installation) == installation.old and said(records(installation)) == before
    assert record.former_data(installation.program) == [] and record.move_under_way(installation.program) is None
    with pytest.raises(ValueError, match="DATA_MOVE_NOT_UNDOABLE"):
        switch.undo(installation.program)


def test_the_old_folder_gets_another_name_once_the_program_was_seen(installation):
    switch.confirm(installation.program)  # not yet: nothing was switched
    assert installation.old.is_dir()
    switch.switch(installation.program)
    before = content(installation.old)
    with (installation.old / "installer-default-language.json").open("rb"):  # a file of it is open
        switch.confirm(installation.program)
        assert installation.old.is_dir() and record.move_under_way(installation.program)["stage"] == record.SWITCHED
    installation.old.with_name(f"{installation.old.name}.moved-{switch.date.today():%Y%m%d}").mkdir()  # of an earlier move
    switch.confirm(installation.program)
    assert record.move_under_way(installation.program) is None and not installation.old.exists()
    kept = Path(record.read(installation.program)["former"][-1]["kept_as"])
    assert kept.name.endswith("-2") and content(kept) == before
    switch.confirm(installation.program)
    assert opened(installation) == installation.new


def test_an_old_folder_that_is_gone_is_no_error(installation):
    switch.switch(installation.program)
    shutil.rmtree(installation.old)
    switch.confirm(installation.program)
    assert record.read(installation.program)["former"][-1]["kept_as"] is None


def test_the_data_can_be_moved_again(installation, short_folder):
    switch.switch(installation.program)
    switch.confirm(installation.program)
    third = short_folder / "third"
    copying.copy_data(installation.new, third, lambda size: None)
    record.begin(installation.program, installation.new, third)
    switch.switch(installation.program)
    assert opened(installation) == third
    assert record.former_data(installation.program) == [installation.old, installation.new]


def test_another_start_waits_while_a_switch_is_finished(installation, monkeypatch):
    assert interrupted(monkeypatch, lambda: switch.switch(installation.program), 3)
    release = update_startup.lock_file(installation.program / "data-move.lock", share=False)
    with pytest.raises(RuntimeError, match="UPDATE_MAINTENANCE_IN_PROGRESS"):
        switch.finish_interrupted(installation.program)
    release()
    switch.finish_interrupted(installation.program)
    assert opened(installation) == installation.new


# ── what may take the data ──

@pytest.fixture
def ask(installed, short_folder):
    def ask(chosen, keep_out=()):
        return check.check(installed.program, installed.data, Path(chosen), keep_out)
    return SimpleNamespace(check=ask, program=installed.program, data=installed.data, folder=short_folder)


def codes(result):
    return [refusal.code for refusal in result.refusals]


def test_an_empty_or_new_folder_takes_the_data_itself(ask):
    (ask.folder / "empty").mkdir()
    for chosen in (ask.folder / "empty", ask.folder / "new" / "folder"):
        result = ask.check(chosen)
        assert result.target == chosen and codes(result) == []
        assert result.bytes == sum(file.stat().st_size for file in ask.data.rglob("*") if file.is_file()) and result.free > 0
    assert not (ask.folder / "new").exists()


def test_in_a_folder_with_files_one_of_its_own_is_made(ask):
    (ask.folder / "mine").mkdir()
    (ask.folder / "mine/notes.txt").write_text("mine")
    assert ask.check(ask.folder / "mine").target == ask.folder / "mine" / "Memorive-Data"
    assert check.target_in(Path("D:/")) == Path("D:/Memorive-Data")
    assert check.target_in(Path("Q:/Data")) == Path("Q:/Data/Memorive-Data")  # Setup takes no path that short


@pytest.mark.parametrize("chosen", ["relative", "Q:/no such drive/x", __file__])
def test_what_is_no_folder_takes_nothing(ask, chosen):
    assert codes(ask.check(chosen)) == ["DATA_MOVE_FOLDER_NOT_FOUND"]


def test_the_data_stays_apart_from_the_program_and_the_storage_locations(ask):
    library = ask.folder / "Library"
    for chosen in (ask.data / "inside", ask.program / "inside", library / "inside", ask.folder / "Library"):
        assert "DATA_MOVE_FOLDER_IN_USE" in codes(ask.check(chosen, [library]))
    assert "DATA_MOVE_FOLDER_IN_USE" in codes(ask.check(ask.folder / "around", [ask.folder / "around" / "Library"]))
    assert codes(ask.check(ask.folder / "Library 2", [library])) == []


def test_other_peoples_files_are_not_touched(ask):
    target = ask.folder / "mine" / "Memorive-Data"
    target.mkdir(parents=True)
    (target / "mine.txt").write_text("mine")
    assert codes(ask.check(ask.folder / "mine")) == ["DATA_MOVE_TARGET_NOT_EMPTY"]
    (ask.folder / "there.incoming").mkdir()
    (ask.folder / "there.incoming/mine.txt").write_text("nobody knows what")
    assert codes(ask.check(ask.folder / "there")) == ["DATA_MOVE_TARGET_NOT_EMPTY"]
    record.begin(ask.program, ask.data, ask.folder / "there")  # of the move that was interrupted
    assert codes(ask.check(ask.folder / "there")) == []


@pytest.mark.parametrize("change, code", [
    (lambda patch: patch.setattr(check, "_FIXED_DRIVE", -1), "DATA_MOVE_DRIVE_NOT_FIXED"),
    (lambda patch: patch.setattr(check, "FILE_SYSTEMS", ("another",)), "DATA_MOVE_FILE_SYSTEM"),
    (lambda patch: patch.setattr(check.shutil, "disk_usage", lambda folder: SimpleNamespace(free=check.SPARE_BYTES)), "DATA_MOVE_NO_SPACE"),
    (lambda patch: patch.setattr(Path, "mkdir", lambda *_, **__: (_ for _ in ()).throw(PermissionError())), "DATA_MOVE_FOLDER_NOT_WRITABLE"),
])
def test_a_drive_that_cannot_take_the_data(ask, monkeypatch, change, code):
    change(monkeypatch)
    assert codes(ask.check(ask.folder / "there")) == [code]


def test_what_is_there_already_of_the_copy_needs_no_space_again(ask, monkeypatch):
    size = ask.check(ask.folder / "there").bytes
    record.begin(ask.program, ask.data, ask.folder / "there")
    (ask.folder / "there.incoming").mkdir()
    (ask.folder / "there.incoming/part").write_bytes(b"x" * size)
    monkeypatch.setattr(check.shutil, "disk_usage", lambda folder: SimpleNamespace(free=check.SPARE_BYTES))
    assert codes(ask.check(ask.folder / "there")) == []


def test_a_folder_behind_a_link_takes_nothing(ask):
    import _winapi
    (ask.folder / "real").mkdir()
    _winapi.CreateJunction(str(ask.folder / "real"), str(ask.folder / "link"))
    assert codes(ask.check(ask.folder / "link" / "there")) == ["DATA_MOVE_FOLDER_IS_A_LINK"]


def test_a_place_where_a_path_would_be_too_long(ask):
    name = "x" * (255 - len(str(ask.data)) - 1)
    (ask.data / name).write_bytes(b"")
    assert len(str(ask.data / name)) == 255
    result = ask.check(ask.folder / "a much longer name than the other")
    assert codes(result) == ["DATA_MOVE_PATH_TOO_LONG"] and result.refusals[0].detail == name
    assert codes(ask.check(ask.folder / "D" / "abc")) == []
    (ask.data / name).unlink()
    long = windows_io_path(ask.data / ("y" * 200) / ("z" * 200))  # reached by its long form today, and there
    long.mkdir(parents=True)
    (long / "file").write_bytes(b"")
    assert codes(ask.check(ask.folder / "a much longer name than the other")) == []


def test_a_link_in_the_data_is_said_before(ask):
    import _winapi
    _winapi.CreateJunction(str(ask.folder), str(ask.data / "link"))
    assert codes(ask.check(ask.folder / "there")) == ["DATA_MOVE_LINK_IN_DATA"]


@pytest.mark.parametrize("plan, stands_in_the_way", [
    ({"stage": "VERIFIED"}, False), ({"stage": "COMPLETE", "new_version": "v2"}, False), ({"stage": "ROLLED_BACK", "new_version": "v2"}, False),
    ({"stage": "APPLYING", "new_version": "v2"}, True), ({"stage": "RECOVERY_REQUIRED", "new_version": "v2"}, True)])
def test_an_update_that_is_being_made_comes_first(ask, plan, stands_in_the_way):
    save(ask.program / "updates/op-1/transaction.json", plan)
    assert codes(ask.check(ask.folder / "there")) == (["DATA_MOVE_UPDATE_UNFINISHED"] if stands_in_the_way else [])


def test_an_update_that_stopped_comes_first(ask):
    save(ask.program / "updates/activation-gate.json", {})
    assert codes(ask.check(ask.folder / "there")) == ["DATA_MOVE_UPDATE_UNFINISHED"]
