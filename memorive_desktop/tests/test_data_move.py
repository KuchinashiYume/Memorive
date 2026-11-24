"""Moving the data folder of an installation: the copy, the records that say where the data is, and what may take it.

Whatever is interrupted, there is one data folder the program opens, and no file is lost.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import threading
from types import SimpleNamespace

import pytest

import product_identity
import update_startup
from active_place import active_place
from data_move import check, copying, former, record, switch
from memorive.documents.storage import files as storage_files
from memorive.platform.windows_paths import windows_io_path
from test_active_place import OWNER, installed, save, short_folder  # noqa: F401 (fixtures)
from update_service import UpdateService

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
                                                     "previous": {"data_root": str(old), "program_root": str(program)}})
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
                       "updates/active-profile.json", "updates/op-1/transaction.json"}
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


@pytest.mark.parametrize("after", range(12))
def test_an_interrupted_switch_is_finished_at_the_next_start(installation, monkeypatch, after):
    went = interrupted(monkeypatch, lambda: switch.switch(installation.program), after)
    assert went == (after < 11)
    # A start that did not finish it first would open the one or the other, or stop: never a mixture.
    assert opened(installation) == (
        installation.old if after < 6 else "INSTALL_PROFILE_VERSION_DATA_MISMATCH" if after < 8 else
        "UPDATE_ACTIVE_VERSION_MISMATCH" if after < 10 else installation.new)
    switch.finish_interrupted(installation.program)
    switch.finish_interrupted(installation.program)
    assert opened(installation) == (installation.old if after == 0 else installation.new)
    assert record.former_data(installation.program) == ([] if after == 0 else [installation.old])
    assert content(installation.old)["data-owner.json"] != content(installation.new)["data-owner.json"] or after == 0


def test_an_interrupted_switch_keeps_what_was_written_since(installation, monkeypatch):
    """Setup may have put a newer version into the program folder before the program was started again."""
    assert interrupted(monkeypatch, lambda: switch.switch(installation.program), 6)
    current = json.loads((installation.program / "current.json").read_text("utf-8"))
    save(installation.program / "current.json", dict(current, package_id="newer"))
    switch.finish_interrupted(installation.program)
    again = json.loads((installation.program / "current.json").read_text("utf-8"))
    assert again["package_id"] == "newer" and again["data_root"] == str(installation.new)


@pytest.mark.parametrize("after", range(1, 10))
def test_a_switch_whose_new_place_is_gone_goes_back(installation, monkeypatch, after):
    """Its drive is not connected at the next start, or not unlocked yet. The old place is as it was."""
    before = {path: json.loads(value) for path, value in records(installation).items()}
    interrupted(monkeypatch, lambda: switch.switch(installation.program), after)
    away = installation.new.rename(installation.new.with_name("away"))
    switch.finish_interrupted(installation.program)
    assert opened(installation) == installation.old and record.former_data(installation.program) == []
    assert {path: json.loads(value) for path, value in records(installation).items()} == before
    move = record.move_under_way(installation.program)
    assert (move["stage"], move["error"]) == (record.COPIED, "DATA_MOVE_PLACE_NOT_THERE")
    away.rename(installation.new)
    if after > 3:  # the copy names itself already: nothing of it is taken for an unfinished one
        assert check.unfinished_copy(installation.program, installation.new) is None
        return
    assert check.unfinished_copy(installation.program, installation.new) == installation.new
    switch.switch(installation.program)  # the user goes on with it
    assert opened(installation) == installation.new


@pytest.mark.parametrize("nth", range(1, 11))
def test_a_switch_that_cannot_be_recorded_stays_at_the_old_place(installation, monkeypatch, nth):
    real, written = switch.write, []

    def write(path, value):
        written.append(path)
        if len(written) == nth:
            raise PermissionError(13, "refused", str(path))
        real(path, value)

    monkeypatch.setattr(switch, "write", write)
    if nth == 10:  # all nine records were written
        switch.switch(installation.program)
        assert opened(installation) == installation.new
        return
    with pytest.raises(PermissionError):
        switch.switch(installation.program)
    assert opened(installation) == installation.old and record.former_data(installation.program) == []
    assert record.move_under_way(installation.program)["stage"] == record.COPIED
    assert record.move_under_way(installation.program)["error"] == "PermissionError"
    assert check.unfinished_copy(installation.program, installation.new) == installation.new
    switch.switch(installation.program)  # the user goes on with it
    assert opened(installation) == installation.new


def test_the_record_of_a_move_may_be_in_use_for_a_moment(installation):
    """The window that made the move looks at it while the program it started changes it."""
    held = [update_startup.lock_file(installation.program / record.FILE, share=False)]
    threading.Timer(0.3, lambda: held.pop()()).start()
    assert record.move_under_way(installation.program)["stage"] == record.COPIED and not held
    held.append(update_startup.lock_file(installation.program / record.FILE, share=False))
    threading.Timer(0.3, lambda: held.pop()()).start()
    record.advance(installation.program, record.COPIED, error="X")
    assert record.move_under_way(installation.program)["error"] == "X" and not held


def test_a_record_may_name_what_the_old_place_stands_for(installation, tmp_path):
    """A drive letter for a folder or a short name: one record says the one, another what it stands for."""
    import _winapi
    other = tmp_path / "other name"
    _winapi.CreateJunction(str(installation.old), str(other))
    current = json.loads((installation.program / "current.json").read_text("utf-8"))
    save(installation.program / "current.json", dict(current, data_root=str(other)))
    record.begin(installation.program, other, installation.new)
    switch.switch(installation.program)
    for name in ("current.json", "updates/binding.json"):
        assert json.loads((installation.program / name).read_text("utf-8"))["data_root"] == str(installation.new)


@pytest.mark.parametrize("after", range(9))
def test_a_move_is_undone_as_long_as_the_program_was_not_seen(installation, monkeypatch, after):
    def said(values):
        return {path: json.loads(value) for path, value in values.items()}
    before = said(records(installation))
    switch.switch(installation.program)
    went = interrupted(monkeypatch, lambda: switch.undo(installation.program), after)
    assert went == (after < 8)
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
        assert switch.confirm(installation.program) is False
        assert installation.old.is_dir() and record.move_under_way(installation.program) is None  # it is over all the same
        assert record.read(installation.program)["former"][-1]["kept_as"] == str(installation.old)
    installation.old.with_name(f"{installation.old.name}.moved-{switch.date.today():%Y%m%d}").mkdir()  # of an earlier move
    assert switch.confirm(installation.program) is True
    assert record.move_under_way(installation.program) is None and not installation.old.exists()
    kept = Path(record.read(installation.program)["former"][-1]["kept_as"])
    assert kept.name.endswith("-2") and content(kept) == before
    switch.confirm(installation.program)
    assert opened(installation) == installation.new


def test_data_that_is_back_where_it_was_is_no_old_folder(installation):
    """Its old folder could not have another name, the user deleted it, and moves the data there again."""
    switch.switch(installation.program)
    with (installation.old / "installer-default-language.json").open("rb"):
        switch.confirm(installation.program)
    shutil.rmtree(installation.old)
    copying.copy_data(installation.new, installation.old, lambda size: None)
    record.begin(installation.program, installation.new, installation.old)
    switch.switch(installation.program)
    switch.confirm(installation.program)
    switch.confirm(installation.program)
    assert opened(installation) == installation.old
    assert [move["kept_as"] is None for move in record.read(installation.program)["former"]] == [True, False]
    with pytest.raises(ValueError, match="DATA_MOVE_NOT_A_FORMER_FOLDER"):
        former.remove(installation.program, installation.old)


def test_data_that_was_moved_back_keeps_its_name(installation):
    """What was the data before has another name since, and this place is the data again."""
    switch.switch(installation.program)
    switch.confirm(installation.program)
    copying.copy_data(installation.new, installation.old, lambda size: None)
    record.begin(installation.program, installation.new, installation.old)
    switch.switch(installation.program)
    for _start in range(2):
        switch.confirm(installation.program)
        assert opened(installation) == installation.old
    assert len(record.former_data(installation.program)) == 2 and not installation.new.exists()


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


# ── a portable copy that was moved ──

class UpdatedCopy:
    """A portable copy after an update: the entry in its folder, its versions and records beside it."""

    def __init__(self, base: Path):
        self.base = base
        folder, program, data = self.folder, self.program, self.data
        version, state = program / "versions/v1", data / STATE
        state.mkdir(parents=True)
        self.exe.parent.mkdir(parents=True)
        self.exe.write_bytes(b"program")
        common = {"schema": 1, "owner": OWNER, "contract": product_identity.INSTALL_CONTRACT, "program_root": str(program),
                  "version": str(version), "package_id": product_identity.BINDING["package_id"], "data_root": str(data),
                  "webview_root": str(switch.webview_folder(base / "w", data))}
        save(program / "install-owner.json", {"owner": OWNER, "root": str(program)})
        save(program / "current.json", common)
        save(version / "version-state.json", common)
        save(version / "manifest.json", {
            "schema": 1, "contract": product_identity.INSTALL_CONTRACT, "package_id": product_identity.BINDING["package_id"],
            "app_exe": self.exe.name, "members": [{"path": "app/" + self.exe.name, "size": 7,
                                                   "sha256": hashlib.sha256(b"program").hexdigest()}]})
        save(data / "data-owner.json", {"owner": OWNER, "data_root": str(data)})
        (data / "mine.txt").write_text("mine", encoding="utf-8")
        for place in (program, folder):
            save(place / "memorive-launch.json", {"schema": "MemoriveStableLaunch-v1", "program_root": str(program)})
        bound = {"schema": "MemoriveUpdateBinding-v1", "program_root": str(program), "data_root": str(data), "state_root": str(state),
                 "source_app": str(self.exe.parent), "portable": True, "legacy_entry": str(folder / "Memorive.exe")}
        save(program / "updates/binding.json", bound)
        save(program / "updates/active-profile.json", {
            "schema": "MemoriveActiveUpdateProfile-v1", "program_root": str(program), "data_root": str(data), "state_root": str(state),
            "package_id": product_identity.BINDING["package_id"], "operation_id": "op-1", "version": str(version)})
        save(program / "updates/op-1/transaction.json", {
            "stage": "COMPLETE", "target_package_id": product_identity.BINDING["package_id"], "new_version": str(version),
            "previous_binding": dict(bound, source_app=str(folder))})

    folder = property(lambda self: self.base / "Memorive")
    program = property(lambda self: self.base / "Memorive.managed")
    data = property(lambda self: self.folder / "sandbox_profile")
    exe = property(lambda self: self.program / "versions/v1/app" / product_identity.BINDING["main_executable"])

    def moved(self, base: Path):
        """As Windows moves the two folders."""
        base.mkdir(parents=True)
        for folder in (self.folder, self.program):
            folder.rename(base / folder.name)
        self.base = base
        return self

    def names(self, place: Path):
        """The records that name this place."""
        return [path.name for folder in (self.folder, self.program) for path in folder.rglob("*.json")
                if str(place).replace(chr(92), "/") in path.read_text("utf-8").replace(chr(92) * 2, "/")]


@pytest.fixture
def copy(short_folder):
    return UpdatedCopy(short_folder / "a")


def copy_opens(copy):
    return opened(SimpleNamespace(exe=copy.exe))


@pytest.mark.parametrize("to", ["b", "a/Memorive/deeper"])  # elsewhere, or into a folder with the name it had
def test_an_updated_portable_copy_that_was_moved_opens_its_data(copy, short_folder, to):
    assert copy_opens(copy) == copy.data
    before, webviews = copy.base, short_folder / "v"  # as of another user
    aside = copy.moved(short_folder / "aside").moved(short_folder / to)
    assert copy_opens(aside) != copy.data
    switch.follow_moved_copy(copy.program, webviews)
    assert copy_opens(copy) == copy.data and (copy.data / "mine.txt").exists()
    if to == "b":
        assert copy.names(before) == []
    current = json.loads((copy.program / "current.json").read_text("utf-8"))
    assert current["webview_root"] == str(switch.webview_folder(webviews, copy.data))
    as_it_is = records(copy)
    switch.follow_moved_copy(copy.program, webviews)
    assert records(copy) == as_it_is


@pytest.mark.parametrize("after", range(10))
@pytest.mark.parametrize("to", ["b", "a/Memorive/deeper"])
def test_the_records_of_a_moved_copy_are_changed_again_after_an_interruption(copy, short_folder, monkeypatch, after, to):
    copy.moved(short_folder / "aside").moved(short_folder / to)
    went = interrupted(monkeypatch, lambda: switch.follow_moved_copy(copy.program, short_folder / "w"), after)
    assert went == (after < 9)
    binding = json.loads((copy.program / "updates/binding.json").read_text("utf-8"))
    assert (Path(binding["program_root"]) == copy.program) == (not went)  # which tells the entry that it is not done
    switch.follow_moved_copy(copy.program, short_folder / "w")
    assert copy_opens(copy) == copy.data
    if to == "b":
        assert copy.names(short_folder / "a") == []


def test_the_copy_it_was_made_from_stays_as_it_is(copy, short_folder):
    before = content(copy.base)
    shutil.copytree(copy.base, short_folder / "b")
    twin = object.__new__(UpdatedCopy)
    twin.base = short_folder / "b"
    switch.follow_moved_copy(twin.program, short_folder / "w")
    assert copy_opens(twin) == twin.data and content(copy.base) == before
    assert copy_opens(copy) == copy.data


def test_an_update_that_has_to_be_recovered_keeps_the_place_it_names(copy, short_folder):
    save(copy.program / "updates/activation-gate.json", {})
    copy.moved(short_folder / "b")
    before = content(copy.base)
    with pytest.raises(RuntimeError, match="UPDATE_RECOVERY_REQUIRED"):
        switch.follow_moved_copy(copy.program, short_folder / "w")
    assert content(copy.base) == before


def test_a_portable_copy_that_was_moved_can_look_for_updates(tmp_path):
    """It was not updated yet: it starts as it is, but the update helper takes only a binding to the place it is at."""
    program, folder = tmp_path / "b/Memorive.managed", tmp_path / "b/Memorive"
    save(program / "install-owner.json", {"owner": OWNER, "root": str(tmp_path / "a/Memorive.managed")})
    save(program / "updates/binding.json", {
        "schema": "MemoriveUpdateBinding-v1", "program_root": str(tmp_path / "a/Memorive.managed"), "portable": True,
        "data_root": str(tmp_path / "a/Memorive/sandbox_profile"), "state_root": str(tmp_path / "a/Memorive/sandbox_profile/s"),
        "source_app": str(tmp_path / "a/Memorive"), "legacy_entry": str(tmp_path / "a/Memorive/Memorive.exe")})
    save(folder / "sandbox_profile/data-owner.json", {"owner": OWNER, "data_root": str(tmp_path / "a/Memorive/sandbox_profile")})
    service = object.__new__(UpdateService)
    service._context = lambda: (None, program, folder / "sandbox_profile", folder, True)
    service._ensure_binding()
    text = "".join(path.read_text("utf-8") for path in tmp_path.rglob("*.json"))
    assert json.dumps(str(tmp_path / "a"))[1:-1] not in text
    binding = json.loads((program / "updates/binding.json").read_text("utf-8"))
    assert binding["program_root"] == str(program) and binding["legacy_entry"] == str(folder / "Memorive.exe")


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
    """For a database: its journal, whose name is longer, has to have room too. Every other file has the long form."""
    name = "x" * (251 - len(str(ask.data)) - len("/.sqlite3")) + ".sqlite3"
    (ask.data / name).write_bytes(b"")
    (ask.data / ("w" * (len(name) - 5) + ".json")).write_bytes(b"")
    assert len(str(ask.data / name)) == 251
    same, longer = ask.folder / "D" / ("a" * (len(str(ask.data)) - len(str(ask.folder)) - 3)), ask.folder / "a much longer name than the other"
    assert len(str(same)) == len(str(ask.data)) and codes(ask.check(same)) == []
    for place in (same.with_name(same.name + "a"), longer):
        result = ask.check(place)
        assert codes(result) == ["DATA_MOVE_PATH_TOO_LONG"] and result.refusals[0].detail == name
    (ask.data / name).unlink()
    assert codes(ask.check(longer)) == []
    long = windows_io_path(ask.data / ("y" * 100) / ("z" * 200))  # too long today already, where long paths are allowed
    long.mkdir(parents=True)
    (long / "a.sqlite3").write_bytes(b"")
    assert codes(ask.check(longer)) == []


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
