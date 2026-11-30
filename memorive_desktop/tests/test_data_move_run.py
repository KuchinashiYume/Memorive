"""The move of the data as the user sees it: waiting, copying, going back, what is left of one that did not go on, deleting
the old folder, and the window's calls (data_location.*)."""
from __future__ import annotations

from concurrent.futures import Future
import functools
import json
import logging
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest

import data_location
import product_identity
import update_maintenance
import update_startup
from data_move import check, copying, former, processes, record, run, switch
from memorive.desktop.api import ProductApi, settings_page
from test_active_place import installed, save, short_folder  # noqa: F401 (fixtures)
from test_data_move import content
from update_service import UpdateService

pytestmark = pytest.mark.skipif(os.name != "nt", reason="installations are on Windows")
ROOT = Path(__file__).resolve().parents[1]


class Place:
    """An installation whose data is to move, and what is done with it."""

    def __init__(self, installed, folder):
        self.program, self.old, self.exe = installed.program, installed.data, installed.exe
        self.new = folder / "other drive" / "Memorive-Data"
        for name, value in {"workspace/a.txt": b"a" * 5000, "workspace/论文.pdf": b"%PDF", "workspace/in/two folders/b.txt": b"b",
                            "temp/scratch": b"-"}.items():
            (self.old / name).parent.mkdir(parents=True, exist_ok=True)
            (self.old / name).write_bytes(value)
        self.before = content(self.old)
        self.starts = []

    def ask(self, **more):
        record.begin(self.program, self.old, self.new, **more)

    def move(self, *, seen=True, **options):
        def start(program):
            self.starts.append(self.opened())
            if seen:
                switch.confirm(program)  # what the program does when its window is there

        def told(what):
            return lambda: self.told.append(what)

        self.told = []
        return run.Move(self.program, **{"start": start, "stop": told("stop"), "alone": told("alone"), "over": told("over"), **options})

    def opened(self):
        return product_identity.installed_environment(str(self.exe), {})

    def mine(self, folder):
        return {name: value for name, value in content(folder).items() if name.startswith("workspace/")}

    @property
    def files(self):
        return {name: value for name, value in self.before.items() if name.startswith("workspace/")}


@pytest.fixture
def place(installed, short_folder):
    place = Place(installed, short_folder)
    place.ask()
    return place


def until(condition):
    for _ in range(400):
        if condition():
            return
        time.sleep(0.02)
    raise AssertionError("it did not happen")


def beside(move):
    thread = threading.Thread(target=move.run, daemon=True)
    thread.start()
    return thread


def ended(thread):
    thread.join(30)
    assert not thread.is_alive(), "the move does not end"


def test_the_data_is_moved_and_opened_at_its_new_place(place):
    move = place.move()
    move.run()
    assert move.state()["phase"] == run.DONE and place.starts == [place.new] and place.opened() == place.new
    assert place.told == ["stop", "alone", "over"]
    assert place.mine(place.new) == place.files and not any((place.new / "temp").iterdir())  # made by the start
    kept = Path(record.read(place.program)["former"][0]["kept_as"])
    assert not place.old.exists() and place.mine(kept) == place.files
    assert not check.incoming(place.new).exists() and record.move_under_way(place.program) is None
    for lock in (place.program / "transaction.lock", place.new / ".memorive-update.lock"):
        update_startup.lock_file(lock, share=False)()  # nothing is held any more


def test_it_goes_into_the_empty_folder_the_user_chose(place):
    place.new.mkdir(parents=True)
    move = place.move()
    move.run()
    assert move.state()["phase"] == run.DONE and place.opened() == place.new


def test_it_waits_until_nothing_has_the_data_open(place, monkeypatch):
    monkeypatch.setattr(run, "users_of", lambda program: ["codex.exe"])
    release = update_startup._share_lock(place.old)  # an agent's
    move = place.move()
    thread = beside(move)
    until(lambda: move.state()["users"] == ["codex.exe"])
    assert move.state()["phase"] == run.WAITING and place.starts == [] and not place.new.parent.exists() and place.told == ["stop"]
    release()
    ended(thread)
    assert move.state()["phase"] == run.DONE


def test_nothing_else_opens_the_data_or_changes_the_installation_meanwhile(place, monkeypatch):
    def refused():
        for path in (place.old / ".memorive-update.lock", place.program / "transaction.lock", place.program / "updates/operation.lock",
                     place.program / "data-move.lock"):
            with pytest.raises(RuntimeError, match="UPDATE_MAINTENANCE_IN_PROGRESS"):
                update_startup.lock_file(path, share=True)
        return True

    (place.program / "updates").mkdir()
    real, seen = run.copy_data, []
    monkeypatch.setattr(run, "copy_data", lambda *arguments: (seen.append(refused()), real(*arguments))[1])
    place.move(alone=lambda: seen.append(refused())).run()  # from then on it need not be the one window of the data
    assert seen == [True, True]


def test_what_uses_the_data_is_ended_before_anything_is_held(place):
    def stop():
        update_startup.lock_file(place.old / ".memorive-update.lock", share=False)()
        assert not check.incoming(place.new).exists()

    move = place.move(stop=stop)
    move.run()
    assert move.state()["phase"] == run.DONE


def test_a_lock_that_was_given_up_is_not_closed_again_at_the_end(monkeypatch):
    """Its handle may be another file's by then."""
    done = []
    lease = functools.partial(done.append, "closed")
    monkeypatch.setattr(update_startup, "_lease", lease)
    monkeypatch.setattr(update_startup, "atexit", SimpleNamespace(unregister=lambda function: done.append(function is lease)))
    update_startup.release()
    update_startup.release()
    assert done == [True, "closed"]


def test_a_program_that_does_not_end_is_said(place):
    def stop():
        raise RuntimeError("RESEARCH_EXECUTION_STILL_QUIESCING")

    move = place.move(stop=stop)
    ended(beside(move))
    assert move.state()["phase"] == run.FAILED and move.state()["error"] == "RESEARCH_EXECUTION_STILL_QUIESCING"
    assert place.opened() == place.old and place.starts == []
    move.reopen()
    assert place.starts == [place.old] and place.told == ["alone", "over"]  # it would take this window for the open one


@pytest.mark.parametrize("phase", [run.WAITING, run.COPYING])
def test_it_can_be_cancelled(place, monkeypatch, phase):
    move = place.move(seen=False)
    if phase == run.WAITING:
        release = update_startup._share_lock(place.old)
        thread = beside(move)
        until(lambda: move.state()["phase"] == run.WAITING)
        move.cancel()
        ended(thread)
        release()
    else:
        real = copying.copy_file
        monkeypatch.setattr(copying, "copy_file", lambda *arguments, **more: (move.cancel(), real(*arguments, **more))[1])
        ended(beside(move))
    assert move.state()["phase"] == run.CANCELLED and place.starts == [place.old]
    assert place.told[-2:] == ["alone", "over"]  # it would take this window for the open one
    assert content(place.old).keys() >= place.before.keys() and place.mine(place.old) == place.files
    assert not place.new.exists() and not check.incoming(place.new).exists() and record.move_under_way(place.program) is None


def test_a_copy_with_a_file_that_is_read_only_is_dropped_whole(place):
    paper = place.old / "workspace/论文.pdf"
    paper.chmod(0o444)
    copying.copy_data(place.old, check.incoming(place.new), lambda size: None)
    run.drop(place.program)
    paper.chmod(0o666)
    assert not check.incoming(place.new).exists() and check.check(place.program, place.old, place.new).refusals == []


def test_what_stands_in_the_way_by_now_is_said(place):
    place.new.mkdir(parents=True)
    (place.new / "mine.txt").write_text("somebody's, since the user asked")
    move = place.move(seen=False)
    move.run()
    assert move.state()["phase"] == run.FAILED and move.state()["error"] == "DATA_MOVE_TARGET_NOT_EMPTY"
    assert place.starts == [] and record.move_under_way(place.program)["error"] == "DATA_MOVE_TARGET_NOT_EMPTY"
    move.reopen()  # the user read it
    assert place.starts == [place.old] and place.told[-1] == "over"
    assert [file.name for file in place.new.iterdir()] == ["mine.txt"]


def test_a_place_that_is_full_by_now_takes_nothing(place, monkeypatch):
    monkeypatch.setattr(check.shutil, "disk_usage", lambda folder: SimpleNamespace(free=100))
    move = place.move(seen=False)
    ended(beside(move))
    assert move.state()["phase"] == run.FAILED and move.state()["error"] == "DATA_MOVE_NO_SPACE"
    assert not check.incoming(place.new).exists() and place.starts == []


def test_a_program_that_looks_at_the_copy_holds_it_up_for_a_moment(place, monkeypatch):
    """A virus scanner reads new files. While one is open, the folder cannot have its name."""
    real = run.Move._appear

    def appear(move):
        stream = next(check.incoming(place.new).rglob("a.txt")).open("rb")
        threading.Timer(0.8, stream.close).start()
        real(move)

    monkeypatch.setattr(run.Move, "_appear", appear)
    move = place.move()
    ended(beside(move))
    assert move.state()["phase"] == run.DONE and place.opened() == place.new


def test_a_failure_leaves_the_data_where_it_was_and_the_next_attempt_goes_on(place, monkeypatch):
    real = copying.copy_file

    def copy_file(source, target, **more):
        if source.name == "论文.pdf":
            raise PermissionError(13, "denied", str(source))
        return real(source, target, **more)

    with monkeypatch.context() as patch:
        patch.setattr(copying, "copy_file", copy_file)
        move = place.move(seen=False)
        move.run()
    assert move.state()["phase"] == run.FAILED and "论文.pdf" in move.state()["detail"] and move.state()["error"] == "PermissionError"
    assert place.starts == [] and place.mine(place.old) == place.files
    assert (check.incoming(place.new) / "workspace/a.txt").exists()  # what is copied stays for another attempt
    place.ask()
    again = place.move()
    again.run()
    assert again.state()["phase"] == run.DONE and place.mine(place.new) == place.files


class PowerCut(BaseException):
    pass


@pytest.mark.parametrize("where", ["copy_data", "advance COPIED", "rename", "switch", "start"])
@pytest.mark.parametrize("then", ["the program starts", "it goes on", "it is dropped"])
def test_after_a_power_cut_there_is_one_data_folder(place, monkeypatch, where, then):
    def cut(*_, **__):
        raise PowerCut

    move = place.move(seen=False)
    with monkeypatch.context() as patch:
        if where == "copy_data":
            real = copying.copy_file
            patch.setattr(copying, "copy_file", lambda *arguments, **more: (real(*arguments, **more), cut())[1])
        elif where == "advance COPIED":
            patch.setattr(former, "remember", cut)
        elif where == "rename":
            patch.setattr(run.Move, "_appear", cut)
        elif where == "switch":
            patch.setattr(run.switch, "switch", cut)
        else:
            patch.setattr(run.Move, "_see", cut)
        with pytest.raises(PowerCut):
            move.run()
    switch.finish_interrupted(place.program)
    moved = where == "start"
    assert place.opened() == (place.new if moved else place.old)
    if then == "the program starts":
        switch.confirm(place.program)
    elif then == "it is dropped":
        if moved:
            with pytest.raises(ValueError, match="DATA_MOVE_NOT_UNFINISHED"):
                run.drop(place.program)
        else:
            run.drop(place.program)
            assert not place.new.exists() and not check.incoming(place.new).exists() and place.opened() == place.old
    elif not moved:
        if where == "switch":  # the copy has its name already
            assert place.new.exists()
        place.ask()
        again = place.move()
        again.run()
        assert again.state()["phase"] == run.DONE, again.state()
        moved = True
    assert place.opened() == (place.new if moved else place.old)
    assert place.mine(place.opened()) == place.files


def test_a_program_that_does_not_open_there_can_go_back(place, monkeypatch):
    monkeypatch.setattr(run, "users_of", lambda program: ["Memorive.exe"])
    move = place.move(seen=False, seen_within=0)
    thread = beside(move)
    until(lambda: move.state()["phase"] == run.NOT_SEEN)
    assert place.opened() == place.new and place.told == ["stop", "alone"]
    release = update_startup._share_lock(place.new)  # it hangs, with the data open
    move.go_back()
    time.sleep(0.5)
    assert move.state()["phase"] == run.NOT_SEEN and place.opened() == place.new
    release()
    move.go_back()
    thread.join()
    assert move.state()["phase"] == run.CANCELLED and place.starts == [place.new, place.old] and place.opened() == place.old
    assert place.told[-1] == "over"
    assert record.move_under_way(place.program) is None and record.former_data(place.program) == []


def test_a_program_that_was_seen_after_all_does_not_go_back(place):
    move = place.move(seen=False, seen_within=0)
    thread = beside(move)
    until(lambda: move.state()["phase"] == run.NOT_SEEN)
    switch.confirm(place.program)
    move.go_back()
    thread.join()
    assert move.state()["phase"] == run.DONE and place.opened() == place.new


def test_a_folder_that_is_not_the_copy_is_not_deleted_with_it(place):
    for owner in (None, {"data_root": str(place.program)}, ["another"]):
        place.ask()
        record.advance(place.program, record.COPIED)
        place.new.mkdir(parents=True, exist_ok=True)
        (place.new / "mine.txt").write_text("mine")
        if owner is not None:
            save(place.new / "data-owner.json", owner)
        run.drop(place.program)
        assert (place.new / "mine.txt").exists() and record.move_under_way(place.program) is None


# ── the old folder ──

@pytest.fixture
def moved(place):
    place.move().run()
    place.kept = Path(record.read(place.program)["former"][0]["kept_as"])
    return place


def test_the_old_folder_is_deleted_when_the_user_asks(moved):
    size = sum(len(value) for name, value in moved.before.items() if value and not name.startswith("temp/"))
    (moved.kept / "workspace/a.txt").chmod(0o444)
    assert former.remove(moved.program, moved.kept) == {"removed_bytes": size, "left": []}
    assert not moved.kept.exists() and moved.mine(moved.new) == moved.files
    assert record.former_data(moved.program) == [moved.old]  # agents may still name it
    with pytest.raises(ValueError, match="DATA_MOVE_NOT_A_FORMER_FOLDER"):
        former.remove(moved.program, moved.kept)


def test_what_is_not_as_it_was_copied_stays(moved):
    (moved.kept / "workspace/a.txt").write_bytes(b"changed since")
    (moved.kept / "workspace/new.txt").write_bytes(b"new")
    with (moved.kept / "data-owner.json").open("rb"):
        assert sorted(former.remove(moved.program, moved.kept)["left"]) == ["data-owner.json", "workspace/a.txt", "workspace/new.txt"]
    assert content(moved.kept).keys() == {"data-owner.json", "workspace/", "workspace/a.txt", "workspace/new.txt"}
    assert former.remove(moved.program, moved.kept)["left"] == ["workspace/a.txt", "workspace/new.txt"]


def test_a_link_in_the_temporary_folder_is_not_followed(moved, tmp_path):
    import _winapi
    (tmp_path / "mine").mkdir()
    (tmp_path / "mine/file.txt").write_text("somebody's")
    (moved.kept / "temp/tool").mkdir(parents=True, exist_ok=True)
    _winapi.CreateJunction(str(tmp_path / "mine"), str(moved.kept / "temp/tool/link"))
    assert former.remove(moved.program, moved.kept)["left"] == []
    assert not moved.kept.exists() and (tmp_path / "mine/file.txt").read_text() == "somebody's"


def test_a_folder_in_the_old_one_does_not_take_the_data(moved):
    assert [refusal.code for refusal in check.check(moved.program, moved.new, moved.kept / "again").refusals] == ["DATA_MOVE_FOLDER_IN_USE"]
    assert [refusal.code for refusal in check.check(moved.program, moved.new, moved.kept).refusals] == ["DATA_MOVE_FOLDER_IN_USE"]
    shutil.rmtree(moved.kept)
    moved.kept.mkdir()  # the user emptied it
    assert check.check(moved.program, moved.new, moved.kept).refusals == []


@pytest.mark.parametrize("folder", ["the data", "another"])
def test_only_a_folder_that_was_the_data_is_deleted(moved, tmp_path, folder):
    with pytest.raises(ValueError, match="DATA_MOVE_NOT_A_FORMER_FOLDER"):
        former.remove(moved.program, moved.new if folder == "the data" else tmp_path)
    assert moved.mine(moved.new) == moved.files


# ── who has it open ──

def test_the_programs_that_have_memorive_open_are_named(place):
    copy = place.program / "versions/v1/app/Memorive.exe"
    shutil.copy(Path(os.environ["SystemRoot"]) / "System32/cmd.exe", copy)
    assert processes.users_of(place.program) == []
    child = subprocess.Popen([str(copy), "/k"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, creationflags=0x08000000)
    try:
        until(lambda: processes.users_of(place.program))
        assert processes.users_of(place.program) == [processes.running()[os.getpid()].name]  # started by this test
        assert processes.users_of(place.program.with_name("another installation")) == []
    finally:
        child.kill()
        child.wait()


def test_neither_this_process_nor_those_that_led_to_it_are_named(place, monkeypatch):
    """The window, what it started, its entry, an agent's Memorive and the agent."""
    own, exe = os.getpid(), place.program / "versions/v1/app/Memorive.exe"
    table = [(1, 0, "explorer.exe"), (2, 1, "Memorive.exe"), (3, 2, "Memorive.exe"), (own, 3, "Memorive.exe"),
             (4, own, "Memorive.exe"), (8, 4, "Memorive.exe"),  # the service and what it started
             (5, 1, "codex.exe"), (6, 5, "Memorive.exe"), (7, 6, "Memorive.exe")]
    monkeypatch.setattr(processes, "running", lambda: {pid: processes.Process(pid, parent, name) for pid, parent, name in table})
    monkeypatch.setattr(processes, "_file", lambda pid: exe)
    assert processes.users_of(place.program) == ["codex.exe"]


# ── what it is made in ──

def test_the_program_is_started_anew_without_a_folder_in_the_data(place, monkeypatch):
    for name in ("TEMP", "TMP", "APPDATA", "LOCALAPPDATA", "MEMORIVE_WORKSPACE_ROOT"):
        monkeypatch.setenv(name, str(place.old / name))
    values = run.environment(place.program)
    assert not [name for name, value in values.items() if str(place.old).casefold() in value.casefold()]
    assert Path(values["TEMP"]).is_dir()


# ── the window's calls ──

@pytest.fixture
def location(place, monkeypatch):
    """The settings' calls in a running program; nothing is started or closed."""
    record.end(place.program)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(place.exe))
    started = []
    monkeypatch.setattr(run, "start_program", lambda program: (started.append("started"), switch.confirm(program)))
    monkeypatch.setattr(data_location, "users_of", lambda program: [])
    service = {"storage.list": {"locations": [{"path": str(place.old), "built_in": True}, {"path": str(place.new.parent / "Library"), "built_in": False}],
                                "moving": 2}, "list_jobs": {"jobs": [{"job_control_state": "PAUSED"}]},
               "storage.moves": {"moves": [{"paper": "a", "state": "WAITING"}, {"paper": "b", "state": "OFFLINE"}]},
               "settings.workflow_exam_status": {"state": "IDLE"}}
    api = SimpleNamespace(_service=SimpleNamespace(call=lambda method, params: service[method]), _state_dir=place.old / "state",
                          _sample_job=lambda job: bool(job.get("sample")), _single_instance=SimpleNamespace(release=lambda: started.append("no longer the one")),
                          _window=SimpleNamespace(destroy=lambda: started.append("closed")), _stop_for_data_move=lambda: started.append("stopped"))
    return _Location(place, service, started, data_location.DataLocation(api), api)


class _Location:
    def __init__(self, place, service, started, calls, api):
        self.place, self.service, self.started, self._calls, self.api = place, service, started, calls, api

    def call(self, method, **params):
        return self._calls.call("data_location." + method, params)


def test_the_settings_show_where_the_data_is(location):
    until(lambda: location.call("status")["bytes"])
    shown = location.call("status")
    assert shown["path"] == str(location.place.old) and shown["changeable"] is True and shown["why_not"] is None
    assert shown["bytes"] == sum(len(value) for name, value in location.place.before.items() if value and not name.startswith("temp/"))
    assert shown["former"] == [] and shown["unfinished"] is None and shown["free_bytes"] > 0


def test_a_folder_is_checked_before_it_is_chosen(location):
    found = location.call("check", folder=str(location.place.new))
    assert found["target"] == str(location.place.new) and found["refusals"] == [] and found["bytes"] > 5000
    location.service["list_jobs"]["jobs"].append({"job_control_state": "RUNNING", "sample": True})
    assert location.call("check", folder=str(location.place.new))["refusals"] == []
    location.service["list_jobs"]["jobs"].append({"job_control_state": "RUNNING"})
    location.service["storage.moves"]["moves"].append({"paper": "c", "state": "COPYING"})
    assert [refusal["code"] for refusal in location.call("check", folder=str(location.place.new.parent / "Library"))["refusals"]] == [
        "DATA_MOVE_FOLDER_IN_USE", "DATA_MOVE_JOBS_RUNNING", "DATA_MOVE_PAPERS_MOVING"]


def test_answers_exams_and_research_that_run_are_waited_for(location):
    """Closing would end them."""
    futures = [Future(), Future()]
    futures[0].set_result(None)
    location.api._memo = SimpleNamespace(futures=dict(enumerate(futures)))
    location.api._research = SimpleNamespace(has_active_run=lambda: True)

    def codes():
        return [(refusal["code"], refusal["detail"]) for refusal in location.call("check", folder=str(location.place.new))["refusals"]]

    location.service["settings.workflow_exam_status"] = {"state": "RUNNING"}
    assert codes() == [("DATA_MOVE_EXAM_RUNNING", ""), ("DATA_MOVE_ANSWERS_RUNNING", "1"), ("DATA_MOVE_RESEARCH_RUNNING", "")]
    location.service["settings.workflow_exam_status"] = {"state": "INTERRUPTED"}
    futures[1].cancel()
    location.api._research.has_active_run = lambda: False
    assert codes() == []


def test_only_a_folder_that_was_the_data_is_opened(location, monkeypatch, tmp_path):
    place, opened = location.place, []
    monkeypatch.setattr(settings_page.os, "startfile", lambda path, how: opened.append(path), raising=False)
    api = SimpleNamespace(call=lambda method, params: location.call(method.removeprefix("data_location."), **params),
                          _system_effects_enabled=True)
    place.ask()
    place.move().run()
    kept = record.read(place.program)["former"][0]["kept_as"]
    assert settings_page.SettingsPageMixin.open_former_data(api, kept) == {"path": kept, "status": "OPENED"}
    for other in (str(place.new), str(tmp_path), kept + "/workspace"):
        with pytest.raises(ValueError, match="DATA_LOCATION_FORMER_UNKNOWN"):
            settings_page.SettingsPageMixin.open_former_data(api, other)
    assert opened == [kept]


def test_the_window_makes_the_move(location, monkeypatch):
    place, released = location.place, []
    monkeypatch.setattr(update_startup, "release", lambda: released.append(list(location.started)))
    log = logging.getLogger("a log of the window")
    log.addHandler(logging.FileHandler(place.old / "workspace/window.log", encoding="utf-8"))
    log.error("before")
    assert location.call("progress") == {"phase": None}
    for method in ("cancel", "go_back"):
        with pytest.raises(ValueError, match="DATA_MOVE_NOT_UNDER_WAY"):
            location.call(method)
    assert location.call("move", folder=str(place.new))["status"] == "MOVING"
    until(lambda: location.call("progress")["phase"] == run.DONE)
    until(lambda: location.started[-1] == "closed")
    log.error("after")
    assert location.started == ["stopped", "no longer the one", "started", "closed"] and released == [["stopped"]]
    assert place.opened() == place.new and place.mine(place.new).keys() == {*place.files, "workspace/window.log"}
    assert (place.new / "workspace/window.log").read_text("utf-8").strip() == "before" and not log.handlers
    assert location.call("progress")["from"] == str(place.old)


def test_a_move_that_is_not_made_is_read_before_the_program_opens_again(location, monkeypatch):
    place = location.place
    monkeypatch.setattr(location.api, "_stop_for_data_move", lambda: 1 / 0)
    assert location.call("move", folder=str(place.new))["status"] == "MOVING"
    until(lambda: location.call("progress")["phase"] == run.FAILED)
    assert location.call("progress")["error"] == "ZeroDivisionError" and location.started == []
    assert location.call("reopen")["phase"] == run.FAILED and location.started == ["no longer the one", "started", "closed"]
    location.call("cancel")
    monkeypatch.setattr(location._calls, "_move", SimpleNamespace(state=lambda: {"phase": run.COPYING}))
    with pytest.raises(ValueError, match="DATA_MOVE_NOT_FAILED"):
        location.call("reopen")


def test_programs_that_are_connected_are_closed_first(location, monkeypatch):
    monkeypatch.setattr(data_location, "users_of", lambda program: ["codex.exe", "claude.exe"])
    assert location.call("check", folder=str(location.place.new))["refusals"] == [
        {"code": "DATA_MOVE_PROGRAMS_CONNECTED", "detail": "codex.exe, claude.exe"}]


# ── the window's program ──

def test_while_the_data_is_moved_only_the_move_is_answered():
    api = SimpleNamespace(_data_moving=True, _lock=threading.RLock(), _data_location=SimpleNamespace(call=lambda method, params: (method, params)))
    assert ProductApi.call(api, "data_location.progress", {}) == ("data_location.progress", {})
    for method in ("settings.get_state", "updates.status", "memo.library_list", None):
        with pytest.raises(RuntimeError, match="DATA_MOVE_UNDER_WAY"):
            ProductApi.call(api, method, {})


def test_the_move_is_shown_and_the_window_closed_while_a_model_call_is_still_made():
    """close() has the lock until the service has ended, which waits for the call."""
    api = object.__new__(ProductApi)
    api._lock, api._data_moving, api._data_location = threading.RLock(), True, SimpleNamespace(call=lambda method, params: method)
    api._exit_requested, api._window, api._desk_assistant = False, None, SimpleNamespace(window=None)
    answers = queue.Queue()
    with api._lock:
        threading.Thread(target=lambda: answers.put((api.call("data_location.progress"), api.exit_application()["status"])), daemon=True).start()
        assert answers.get(timeout=20) == ("data_location.progress", "EXIT_SCHEDULED")


def test_a_check_for_updates_writes_nothing_into_the_data_that_is_moved(tmp_path):
    service = object.__new__(UpdateService)
    service.receipt, service.record = tmp_path / "updates/desktop-update.json", {"operation_id": None}
    for moving, written in ((True, False), (False, True)):
        service.api = SimpleNamespace(_data_moving=moving)
        service._save()
        assert service.receipt.exists() is written


def test_a_record_that_is_open_elsewhere_stays_as_it_is(tmp_path):
    file = tmp_path / "data-moves.json"
    update_maintenance.write(file, {"move": 1})
    release = update_startup.lock_file(file, share=False)
    try:
        with pytest.raises(PermissionError):
            update_maintenance.write(file, {"move": 2})
    finally:
        release()
    assert json.loads(file.read_text("utf-8")) == {"move": 1} and [path.name for path in tmp_path.iterdir()] == [file.name]


def test_the_window_has_nothing_of_the_data_open_when_it_moves(tmp_path, monkeypatch):
    """The real program with its service. Afterwards every file can be opened alone, and stays as it is."""
    monkeypatch.setenv("MEMORIVE_TEST_CONSOLE_AUTO_EXECUTION", "DISABLED")
    monkeypatch.setenv("MEMORIVE_TEST_CONSOLE_SESSION_ID", "data-move")
    api = ProductApi(tmp_path / "localappdata/state", ROOT / "source", ROOT / "source/facade_method_binding.json",
                     session_source_roots={"codex_home": tmp_path / "no codex", "claude_home": tmp_path / "no claude"})
    pet = []
    api._desk_assistant = SimpleNamespace(window=SimpleNamespace(destroy=lambda: pet.append("gone")), main_window=None)

    def files():
        return {path: path.stat().st_mtime_ns for path in tmp_path.rglob("*") if path.is_file()}

    try:
        for method in ("settings.get_state", "library.list_artifacts", "current_task.list", "messages.list", "memo.library_list", "storage.list"):
            api.call(method, {})
        api._stop_for_data_move()
        assert pet == ["gone"]
        for refused in (lambda: api.call("settings.get_state"), api.core_event_poll, lambda: api.persist_panel_state({}),
                        lambda: api.dispatch({}), api.get_close_policy, lambda: api.assistant_bootstrap({})):
            with pytest.raises(RuntimeError, match="^DATA_MOVE_UNDER_WAY$"):
                refused()
        api._window = SimpleNamespace(destroy=lambda: pet.append("window"))
        assert api.exit_application({})["already_requested"] is False
        until(lambda: "window" in pet)  # it can be closed
        instance = api._single_instance.lock_path
        with pytest.raises(RuntimeError, match="UPDATE_MAINTENANCE_IN_PROGRESS"):
            update_startup.lock_file(instance, share=False)  # still the one window of the data
        api._single_instance.release()
        for path in files():
            update_startup.lock_file(path, share=False)()
        before = files()
        assert api.close()["already_closed"] and files() == before
    finally:
        api.close()


def test_the_lock_of_the_data_is_given_up_once(tmp_path, monkeypatch):
    closed = []
    release = functools.partial(closed.append, "lock")
    update_startup.atexit.register(release)
    monkeypatch.setattr(update_startup, "_lease", release)
    update_startup.release()
    update_startup.release()
    assert closed == ["lock"] and update_startup._lease is None


def test_a_move_that_is_refused_changes_nothing(location):
    location.service["storage.moves"]["moves"].append({"paper": "c", "state": "COPYING"})
    assert location.call("move", folder=str(location.place.new))["status"] == "REFUSED"
    assert location.started == [] and record.move_under_way(location.place.program) is None


def test_an_unfinished_move_is_shown_goes_on_or_is_dropped(location):
    place = location.place
    place.ask()
    record.advance(place.program, record.COPYING, total=9, error="DATA_MOVE_NO_SPACE")
    check.incoming(place.new).mkdir(parents=True)
    assert location.call("status")["unfinished"] == {"target": str(place.new), "stage": "COPYING", "total": 9, "error": "DATA_MOVE_NO_SPACE"}
    assert location.call("check", folder=str(place.new))["refusals"] == []
    elsewhere = location.call("check", folder=str(place.new.parent / "elsewhere"))
    assert elsewhere["refusals"] == [{"code": "DATA_MOVE_ANOTHER_UNFINISHED", "detail": str(place.new)}]
    assert location.call("discard")["unfinished"] is None and not check.incoming(place.new).exists()


def test_the_old_folder_is_shown_until_it_is_deleted(location):
    place = location.place
    place.ask()
    place.move().run()
    kept = record.read(place.program)["former"][0]["kept_as"]
    assert [former["path"] for former in location.call("status")["former"]] == [kept]
    (Path(kept) / "workspace/a.txt").write_bytes(b"changed since")
    until(lambda: location.call("status")["former"][0]["bytes"])
    assert location.call("remove_former", folder=kept)["left"] == ["workspace/a.txt"]
    until(lambda: location.call("status")["former"][0]["bytes"] == len(b"changed since"))
    (Path(kept) / "workspace/a.txt").unlink()
    assert location.call("remove_former", folder=kept)["former"] == [] and not Path(kept).exists()


def test_an_old_folder_the_user_deleted_is_not_shown(location):
    place = location.place
    place.ask()
    place.move().run()
    shutil.rmtree(record.read(place.program)["former"][0]["kept_as"])
    assert location.call("status")["former"] == []


def test_only_an_installation_moves_its_data(location, monkeypatch, tmp_path):
    portable = tmp_path / "Memorive" / "Memorive.exe"
    portable.parent.mkdir()
    portable.write_bytes(b"program")
    (portable.parent / "sandbox_profile").mkdir()
    monkeypatch.setattr(sys, "executable", str(portable))
    assert location.call("status")["why_not"] == "DATA_LOCATION_PORTABLE"
    with pytest.raises(ValueError, match="DATA_LOCATION_PORTABLE"):
        location.call("move", folder=str(tmp_path / "there"))
    updated = tmp_path / "Memorive.managed/versions/v1/app/Memorive.exe"  # the same copy after an update
    save(tmp_path / "Memorive.managed/current.json", {"data_root": str(portable.parent / "sandbox_profile")})
    updated.parent.mkdir(parents=True)
    updated.write_bytes(b"program")
    monkeypatch.setattr(sys, "executable", str(updated))
    assert location.call("status")["why_not"] == "DATA_LOCATION_PORTABLE"
    monkeypatch.setattr(sys, "frozen", False)
    (location.place.old / "state").mkdir()
    assert location.call("status")["why_not"] == "DATA_LOCATION_RUN_FROM_SOURCE"


@pytest.mark.parametrize("method, params", [("check", {}), ("check", {"folder": 5}), ("check", {"folder": ""}), ("status", {"x": "y"}),
                                            ("_place", {}), ("move", {"folder": "x", "force": "y"})])
def test_other_calls_are_refused(location, method, params):
    with pytest.raises(ValueError, match="DATA_LOCATION_PARAMS_INVALID"):
        location.call(method, **params)
