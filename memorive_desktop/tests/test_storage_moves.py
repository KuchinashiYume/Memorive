"""Moving papers between storage locations.

A paper is moved with the products of all its jobs: copied, compared, switched in one transaction of the register, and
only then cleared from where it was. Wherever this is interrupted, the register names the place that holds. What a
paper elsewhere has in the data (the inbox's original, the working copy) is cleared, and fetched when a job starts.
"""
from __future__ import annotations

import _winapi
import hashlib
import json
import threading
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

from memorive.documents.storage import files, mover as mover_module
from memorive.documents.storage.copies import PaperCopies
from memorive.documents.storage.mover import PaperMover
from memorive.documents.storage.papers import PaperJobs
from memorive.documents.storage.service import StorageService
from memorive.platform.folders import BUILT_IN, MaterialPlaces, ProfileFolderManager, StorageOffline
from tests.modules.document_processing.made_pdf import text_pdf

PDF = b"%PDF synthetic " * 4000


def sha(data):
    return hashlib.sha256(data).hexdigest().upper()


PAPER = sha(PDF)
FOLDER = f"[DOC_{PAPER[:16]}] Paper"
CHUNK = json.dumps({"paper_id": f"DOC_{PAPER[:16]}", "chunk_id": "c1", "text": "Raw"}).encode() + b"\n"
TEXTS = {"core-source-document": ("[PDF] Paper.pdf", PDF), "core-raw-document": ("[RawMD] Paper.md", b"# Raw"),
         "core-clean-document": ("[CleanMD] Paper.md", b"# Clean"), "core-chunks": ("[Chunks] Paper.jsonl", CHUNK),
         "core-card": ("[Card] Paper.md", b"# Card")}


class Desk:
    """A profile with one processed paper, a drive for another storage location, and what the service has of them."""

    def __init__(self, root: Path):
        self.root = root
        self.profile = ProfileFolderManager(root / "state" / "profile")
        self.places = MaterialPlaces(self.profile.path_for)
        self.storage = self.places.storage
        self.drive = root / "drive"
        self.drive.mkdir()
        self.location = self.storage.add(self.drive)
        self.jobs, self.held, self.busy = {}, [], set()
        self.inbox_file = self.profile.path_for("INBOX") / "bound" / "paper.pdf"
        self.inbox_file.parent.mkdir(parents=True)
        self.inbox_file.write_bytes(PDF)
        self.working = root / "working"
        self.working_copy = self.working / "文献库" / f"[DOC_{PAPER[:16]}] Paper"
        self.working_copy.mkdir(parents=True)
        for name, data in TEXTS.values():
            (self.working_copy / name).write_bytes(data)
        inbox = SimpleNamespace(
            path_of=lambda locator: self.profile.path_for("INBOX") / locator,
            store=SimpleNamespace(active_content_items=lambda sha256, exclude_item_id: [
                {"item_id": "item", "bound_locator": "bound/paper.pdf"}] if sha256 == PAPER else []))
        self.papers = PaperJobs(self, self.places)
        self.copies = PaperCopies(self.places, self.papers, inbox, self.working)
        self.mover = PaperMover(self.places, self.papers, self.copies, self)
        self.service = StorageService(self.places, self.profile.profile_root, self.mover)
        self.add_job("job-1")

    # what the facade and the worker do
    def add_job(self, job_id, state="SUCCEEDED", extra=()):
        folder = self.places.products_in_data(job_id) / FOLDER
        folder.mkdir(parents=True)
        bindings = []
        for artifact_id, (name, data) in [*TEXTS.items(), *extra]:
            (folder / name).write_bytes(data)
            bindings.append({"artifact_id": artifact_id, "locator": f"core-artifact:{job_id}:{FOLDER}/{name}", "sha256": sha(data)})
        self.jobs[job_id] = {
            "job_id": job_id, "job_type": "memorive-core", "job_control_state": state, "created_at": f"2026-11-24T00:00:0{len(self.jobs)}Z",
            "artifact_bindings": bindings, "source_sha256": PAPER}

    def list_jobs(self):
        return {"jobs": list(self.jobs.values())}

    def get_job(self, job_id):
        return self.jobs[job_id]

    @contextmanager
    def paper_at_rest(self, sha256):
        self.held.append(sha256)
        yield sha256 not in self.busy

    # what a test does
    def move(self, to=None):
        self.storage.register()
        self.service.call("storage.move", {"papers": [PAPER], "location_id": self.location.id if to is None else to})
        return self.work_off()

    def work_off(self):
        """One round of the mover's thread."""
        self.mover.work_off(list(self.mover._due) or [PAPER], threading.Event())
        self.mover._due = {paper: 0.0 for paper in self.mover._due}
        moves = self.service.call("storage.moves", {})["moves"]
        return moves[0] if moves else None

    def products(self, job_id="job-1"):
        folder = self.places.products(job_id)
        return {name: file.read_bytes() for name, file in files.files_in(folder).items()}

    def unplug(self):
        self.drive.rename(self.root / "unplugged")

    def plug_in(self):
        (self.root / "unplugged").rename(self.drive)


WHOLE = {f"{FOLDER}/{name}": data for name, data in TEXTS.values()}


@pytest.fixture
def desk(tmp_path):
    return Desk(tmp_path)


# ── moving ──

def test_a_paper_is_moved_and_leaves_nothing_in_the_data(desk):
    assert desk.move() is None  # nothing is on its way any more
    assert desk.places.products("job-1").samefile(desk.drive / "job-1") and desk.products() == WHOLE
    assert not desk.places.products_in_data("job-1").exists()
    assert not desk.inbox_file.exists() and not desk.working_copy.exists()
    register = desk.storage.register()
    assert register.papers == {} and register.cleanups == ()
    assert register.products == {"job-1": (PAPER, desk.location.id, sum(map(len, WHOLE.values())))}
    assert desk.service.call("storage.list", {})["locations"][1]["papers"] == 1
    assert sorted(path.name for path in desk.drive.iterdir()) == ["job-1", "memorive-storage.json"]


def test_a_paper_goes_to_another_location_and_back_into_the_data(desk):
    desk.move()
    second = desk.root / "second drive"
    second.mkdir()
    other = desk.storage.add(second)
    assert desk.move(other.id) is None
    assert desk.places.products("job-1").samefile(second / "job-1") and not (desk.drive / "job-1").exists()
    assert desk.move(BUILT_IN) is None
    assert desk.places.products("job-1") == desk.places.products_in_data("job-1") and desk.products() == WHOLE
    assert not (second / "job-1").exists() and desk.storage.register().products == {}
    assert desk.inbox_file.read_bytes() == PDF  # a paper in the data has its original and its working copy there
    assert {path.name: path.read_bytes() for path in desk.working_copy.iterdir()} == dict(TEXTS.values())


@pytest.mark.parametrize("to", ["drive", BUILT_IN])
def test_a_later_node_can_be_repeated(desk, to):
    """The executor refuses a job whose first node is done and whose working copy is missing."""
    from memorive.documents.workflow.executor import CorePipelineExecutor
    executor = object.__new__(CorePipelineExecutor)
    executor.sandbox_root = desk.working
    run = SimpleNamespace(completed={"01_DOCUMENT_INGEST"}, paper_id=f"DOC_{PAPER[:16]}")
    executor._ingest_document(run)
    desk.move()
    with pytest.raises(RuntimeError, match="ARTIFACTS_MISSING"):
        executor._ingest_document(run)
    if to == BUILT_IN:
        desk.move(BUILT_IN)
    desk.copies.fetch(PAPER)  # before every job
    executor._ingest_document(run)


def test_all_jobs_of_a_paper_go_together(desk):
    desk.add_job("job-2", extra=[("core-analysis", ("[Analysis] Paper.md", b"# Analysis"))])
    desk.add_job("job-3", state="FAILED")
    desk.places.products_in_data("job-4").mkdir(parents=True)  # a job that delivered nothing
    desk.jobs["job-4"] = dict(desk.jobs["job-3"], job_id="job-4", artifact_bindings=[])
    desk.move()
    assert set(desk.storage.register().products) == {"job-1", "job-2", "job-3"}
    assert desk.products("job-2") == WHOLE | {f"{FOLDER}/[Analysis] Paper.md": b"# Analysis"}
    assert desk.held == [PAPER]


@pytest.mark.parametrize("reason", ["a job is at work", "a job is about to start", "no job succeeded"])
def test_a_paper_waits_until_it_is_processed_and_at_rest(desk, reason):
    if reason == "a job is at work":
        desk.add_job("job-2", state="RUNNING")
    elif reason == "a job is about to start":
        desk.busy.add(PAPER)
    else:
        desk.jobs["job-1"]["job_control_state"] = "FAILED"
    assert desk.move()["state"] == "WAITING"
    assert desk.places.products("job-1") == desk.places.products_in_data("job-1") and desk.inbox_file.exists()
    if reason == "no job succeeded":
        desk.add_job("job-2")
    for job in desk.jobs.values():
        job["job_control_state"] = "SUCCEEDED"
    desk.busy.clear()
    desk.mover.job_ended(PAPER)
    assert desk.work_off() is None and desk.products() == WHOLE and desk.location.id in str(desk.storage.register().products)


def test_a_paper_on_its_way_has_the_name_the_library_gives_it(desk):
    """Its item is not in the inbox any more; a job of it has its name."""
    desk.jobs["job-1"]["snapshots"] = {"resolved_task_input": {"content": {"content_sha256": PAPER, "display_name": "Paper.pdf"}}}
    desk.busy.add(PAPER)
    assert desk.move()["display_name"] == "Paper.pdf"


def test_a_paper_without_a_name_is_on_its_way_too(desk):
    desk.busy.add(PAPER)
    assert desk.move()["display_name"] == ""
    desk.service.call("storage.list", {})


def test_a_new_job_of_a_moved_paper_follows_it(desk):
    desk.move()
    desk.copies.fetch(PAPER)
    desk.add_job("job-2", extra=[("core-analysis", ("[Analysis] Paper.md", b"# Newer"))])
    desk.mover.job_ended(PAPER)
    assert desk.work_off() is None
    assert desk.places.products("job-2").samefile(desk.drive / "job-2") and not desk.places.products_in_data("job-2").exists()
    assert not desk.inbox_file.exists() and not desk.working_copy.exists()


def test_a_job_that_ends_while_other_papers_are_moved_is_not_forgotten(desk, monkeypatch):
    real = desk.mover.step

    def step(paper, jobs):
        if paper != PAPER:  # the one before it in the round
            desk.add_job("job-2")
            desk.mover.job_ended(PAPER)
            return None
        return real(paper, jobs)

    monkeypatch.setattr(desk.mover, "step", step)
    desk.mover.send([PAPER], desk.location.id)
    desk.mover.work_off(["E" * 64, PAPER], threading.Event())
    desk.mover.work_off(list(desk.mover._due), threading.Event())
    assert set(desk.storage.register().products) == {"job-1", "job-2"}


def test_a_drive_that_is_away_is_waited_for(desk):
    desk.unplug()
    move = desk.move()
    assert (move["state"], move["waits_for"], move["location_id"]) == ("OFFLINE", desk.location.id, desk.location.id)
    assert desk.inbox_file.exists() and desk.places.products_in_data("job-1").exists()
    reads = []
    desk.papers.all = lambda: reads.append(1)  # while it waits, the jobs are not read
    assert desk.work_off()["state"] == "OFFLINE" and not reads
    del desk.papers.all
    desk.plug_in()
    assert desk.work_off() is None and desk.products() == WHOLE


def test_a_full_drive_is_said(desk, monkeypatch):
    monkeypatch.setattr(mover_module.shutil, "disk_usage", lambda _: SimpleNamespace(free=mover_module.SPARE_BYTES))
    move = desk.move()
    assert (move["state"], move["total"]) == ("NO_SPACE", sum(map(len, WHOLE.values())))
    monkeypatch.undo()
    assert desk.work_off() is None and desk.products() == WHOLE


def test_a_move_can_be_called_off(desk):
    desk.busy.add(PAPER)
    desk.move()
    desk.service.call("storage.stop", {"papers": [PAPER]})
    desk.busy.clear()
    assert desk.work_off() is None
    assert desk.places.products("job-1") == desk.places.products_in_data("job-1")


def test_a_move_can_be_called_off_while_it_copies(desk, monkeypatch):
    real = files.copy_file

    def stop_then_copy(source, target, sha256=None, copied=lambda size: None):
        desk.service.call("storage.stop", {"papers": [PAPER]})
        return real(source, target, sha256, copied)

    monkeypatch.setattr(files, "copy_file", stop_then_copy)
    assert desk.move() is None
    assert desk.places.products("job-1") == desk.places.products_in_data("job-1") and desk.products() == WHOLE
    assert [path.name for path in desk.drive.iterdir()] == ["memorive-storage.json"] and desk.storage.register().papers == {}


def test_a_move_back_that_is_called_off_leaves_nothing_in_the_data(desk, monkeypatch):
    desk.move()
    real = files.copy_folder

    def copy_then_stop(source, target, copied):
        desk.service.call("storage.stop", {"papers": [PAPER]})
        return real(source, target, copied)

    monkeypatch.setattr(mover_module, "copy_folder", copy_then_stop)
    assert desk.move(BUILT_IN) is None
    assert desk.places.products("job-1").samefile(desk.drive / "job-1") and desk.products() == WHOLE
    assert not desk.inbox_file.exists() and not desk.working_copy.exists()
    assert not desk.places.products_in_data("job-1").exists()


@pytest.mark.parametrize("copied", [1, len(TEXTS), len(TEXTS) + 1, 2 * len(TEXTS)])  # files of two jobs
@pytest.mark.parametrize("in_use", [False, True])
def test_a_location_removed_while_a_paper_is_copied_to_it(desk, monkeypatch, copied, in_use):
    """The register must not name a location that is not on the list: the whole library could not be listed."""
    desk.add_job("job-2")
    if in_use:  # by another paper: the location is marked as removed then, not deleted
        with desk.storage.writing() as db:
            db.execute("INSERT INTO products VALUES('job-9', ?, ?, 1)", ("E" * 64, desk.location.id))
    real, calls = files.copy_file, []

    def remove_the_location(*args, **kwargs):
        result = real(*args, **kwargs)
        calls.append(1)
        if len(calls) == copied:
            desk.service.call("storage.remove", {"location_id": desk.location.id})
        return result

    monkeypatch.setattr(files, "copy_file", remove_the_location)
    assert desk.move() is None
    assert desk.storage.register().papers == {} and not {"job-1", "job-2"} & set(desk.storage.register().products)
    assert desk.products("job-1") == desk.products("job-2") == WHOLE
    assert [path.name for path in desk.drive.iterdir()] == ["memorive-storage.json"]
    assert desk.inbox_file.exists() and desk.working_copy.exists()
    monkeypatch.undo()
    desk.storage.add(desk.drive)
    assert desk.move() is None and desk.products("job-2") == WHOLE
    assert desk.places.products("job-2").samefile(desk.drive / "job-2")


def test_a_register_that_cannot_be_written_leaves_no_copy(desk, monkeypatch):
    real = desk.mover._switch

    def refuse(*args):
        real(*args)
        raise OSError("the data drive is full")

    @contextmanager
    def rolled_back():
        with writing() as db:
            yield db
            raise OSError("the data drive is full")

    writing = desk.storage.writing
    desk.mover.send([PAPER], desk.location.id)
    monkeypatch.setattr(desk.storage, "writing", rolled_back)
    assert desk.work_off()["error"] == "OSError"
    assert [path.name for path in desk.drive.iterdir()] == ["memorive-storage.json"] and desk.storage.register().products == {}
    monkeypatch.setattr(desk.storage, "writing", writing)
    # written, and an error after it: what the register names is not cleared
    monkeypatch.setattr(desk.mover, "_switch", refuse)
    assert desk.work_off()["error"] == "OSError"
    assert desk.places.products("job-1").samefile(desk.drive / "job-1") and desk.products() == WHOLE


def test_what_was_copied_before_a_failure_does_not_stay(desk, monkeypatch):
    """The first of two jobs was copied; the second cannot be."""
    desk.add_job("job-2")
    real, calls = files.copy_folder, []

    def second_fails(source, target, copied):
        calls.append(target.name)
        if len(calls) == 2:
            raise OSError("the drive has an error")
        return real(source, target, copied)

    monkeypatch.setattr(mover_module, "copy_folder", second_fails)
    assert desk.move()["error"] == "OSError"
    assert [path.name for path in desk.drive.iterdir()] == ["memorive-storage.json"]
    assert desk.products("job-1") == WHOLE and desk.storage.register().products == {}


def test_the_thread_goes_on_when_the_jobs_cannot_be_read(desk, monkeypatch):
    real, calls = desk.papers.all, []

    def busy():
        calls.append(1)
        if len(calls) == 1:
            raise OSError("busy")
        return real()

    stopping = threading.Event()
    monkeypatch.setattr(desk.papers, "all", busy)
    monkeypatch.setattr(stopping, "wait", lambda _seconds: None)
    thread = threading.Thread(target=desk.mover.run, args=(stopping,))
    desk.service.call("storage.move", {"papers": [PAPER], "location_id": desk.location.id})
    thread.start()
    deadline = threading.Event()
    for _ in range(100):
        if desk.storage.of_job("job-1") is not None:
            break
        deadline.wait(.05)
    stopping.set()
    thread.join(5)
    assert len(calls) >= 2 and desk.products() == WHOLE and desk.storage.of_job("job-1") is not None


# ── interruptions ──

def interrupt(monkeypatch, place, name, call=1):
    """Let the program end at the nth call of a function."""
    real, calls = getattr(place, name), []

    def end(*args, **kwargs):
        calls.append(1)
        if len(calls) == call:
            raise KeyboardInterrupt
        return real(*args, **kwargs)

    monkeypatch.setattr(place, name, end)


def test_an_interrupted_copy_is_removed_and_done_again(desk, monkeypatch):
    interrupt(monkeypatch, files, "copy_file", 3)
    monkeypatch.setattr(files, "remove_folder", lambda folder: None)  # the power went
    with pytest.raises(KeyboardInterrupt):
        desk.move()
    monkeypatch.undo()
    assert desk.places.products("job-1") == desk.places.products_in_data("job-1") and desk.products() == WHOLE
    assert [path.name for path in desk.drive.iterdir() if path.name.endswith(".moving")]
    desk.mover.remove_remains()
    assert [path.name for path in desk.drive.iterdir()] == ["memorive-storage.json"]
    assert desk.work_off() is None and desk.products() == WHOLE


@pytest.mark.parametrize("to", ["drive", BUILT_IN])
def test_a_whole_copy_whose_name_did_not_reach_the_disk_is_not_removed(desk, to):
    """The register says it is there, and the former place was cleared: it is all there is of the paper."""
    desk.move()
    if to == BUILT_IN:
        desk.move(BUILT_IN)
    lose_the_names(desk.places.products("job-1"))
    desk.mover.remove_remains()
    assert desk.products() == WHOLE


def lose_the_names(folder):
    """The folder, and the file copied last, have their names from after the last time the disk was made to write."""
    last = sorted((folder / FOLDER).iterdir())[-1]
    last.rename(last.with_name(last.name + ".cd34ef56.moving"))
    folder.rename(folder.with_name(folder.name + ".ab12cd34.moving"))


def test_a_drive_that_comes_back_is_looked_at(desk):
    """It was pulled right after a move; the program goes on."""
    desk.move()
    lose_the_names(desk.places.products("job-1"))
    (desk.drive / "job-7.ab12cd34.moving").mkdir()  # of a job that is in the data: a copy that was interrupted
    desk.unplug()
    desk.mover.work_off([], threading.Event())
    desk.plug_in()
    desk.mover.work_off([], threading.Event())
    assert desk.products() == WHOLE
    assert sorted(path.name for path in desk.drive.iterdir()) == ["job-1", "memorive-storage.json"]


def test_a_drive_that_comes_back_is_noticed_while_nothing_is_to_be_moved(desk, monkeypatch):
    desk.move()
    folder = desk.places.products("job-1")
    lose_the_names(folder)
    clock, looks, stopping = [0.0], [], threading.Event()
    monkeypatch.setattr(mover_module, "time", SimpleNamespace(monotonic=lambda: clock[0]))

    def wait(_seconds):
        clock[0] += 1
        if clock[0] > 60:
            stopping.set()

    def online(location, *, now=False):  # away when the program starts, and the next time
        looks.append(clock[0])
        return len(looks) > 3

    monkeypatch.setattr(desk.mover._wake, "wait", wait)
    monkeypatch.setattr(desk.storage, "online", online)
    desk.mover.run(stopping)
    monkeypatch.undo()
    assert desk.products() == WHOLE
    assert 4 <= len(looks) < 12  # not each second


def test_a_drive_that_cannot_be_read_does_not_keep_papers_from_moving(desk, monkeypatch):
    second = desk.root / "second drive"
    second.mkdir()
    other = desk.storage.add(second)
    (desk.drive / "job-7.ab12cd34.moving").mkdir()

    def broken(*_):
        raise OSError("the drive has an error")

    monkeypatch.setattr(desk.mover, "_remove_remain", broken)
    assert desk.move(other.id) is None and desk.products() == WHOLE
    monkeypatch.undo()
    desk.mover.work_off([], threading.Event())
    assert [path.name for path in desk.drive.iterdir()] == ["memorive-storage.json"]


def test_a_copy_that_was_whole_before_the_register_was_written(desk, monkeypatch):
    real = desk.storage.writing

    @contextmanager
    def end():
        raise KeyboardInterrupt
        yield

    desk.service.call("storage.move", {"papers": [PAPER], "location_id": desk.location.id})
    desk.storage.writing = end
    with pytest.raises(KeyboardInterrupt):
        desk.work_off()
    desk.storage.writing = real
    assert (desk.drive / "job-1").is_dir() and desk.products() == WHOLE
    assert desk.places.products("job-1") == desk.places.products_in_data("job-1")
    assert desk.work_off() is None
    assert desk.places.products("job-1").samefile(desk.drive / "job-1") and desk.products() == WHOLE


def test_what_could_not_be_cleared_is_cleared_later(desk):
    card = desk.places.products_in_data("job-1") / FOLDER / "[Card] Paper.md"
    with card.open("rb"):  # open in another program
        assert desk.move() is None
        assert desk.products() == WHOLE and card.exists()
        assert desk.storage.register().cleanups == (("job-1", BUILT_IN),)
        assert desk.service.call("storage.list", {})["to_clear"] == 1
    desk.mover.look(PAPER)  # the next start
    desk.work_off()
    assert not desk.places.products_in_data("job-1").exists() and desk.storage.register().cleanups == ()


def test_a_place_to_be_cleared_that_is_in_use_again_is_kept(desk):
    """From the data to the drive, and back before the rest in the data was cleared."""
    card = desk.places.products_in_data("job-1") / FOLDER / "[Card] Paper.md"
    with card.open("rb"):
        desk.move()
    assert desk.move(BUILT_IN) is None
    assert desk.places.products("job-1") == desk.places.products_in_data("job-1") and desk.products() == WHOLE
    assert desk.storage.register().cleanups == ()
    desk.mover.look(PAPER)
    desk.work_off()
    assert desk.products() == WHOLE


def test_only_what_the_new_place_has_is_removed(desk):
    """A file the user put there, and one that is another one there."""
    former = desk.places.products_in_data("job-1") / FOLDER
    real = files.copy_folder

    def copy_then_change(source, target, copied):
        result = real(source, target, copied)
        (former / "my notes.txt").write_text("mine")
        (former / "[Card] Paper.md").write_bytes(b"# Changed while it was copied")
        return result

    mover_module.copy_folder = copy_then_change
    try:
        desk.move()
    finally:
        mover_module.copy_folder = real
    assert sorted(path.name for path in former.iterdir()) == ["[Card] Paper.md", "my notes.txt"]
    assert desk.products() == WHOLE and desk.storage.register().cleanups == (("job-1", BUILT_IN),)


def test_what_a_folder_junction_leads_to_is_left_alone(desk, tmp_path):
    """The user put a junction to a folder of their own among the products."""
    outside = tmp_path / "mine"
    (outside / "below").mkdir(parents=True)
    (outside / "empty").mkdir()
    (outside / "a.txt").write_text("mine")
    (outside / "below" / "b.txt").write_text("mine too")
    former = desk.places.products_in_data("job-1")
    _winapi.CreateJunction(str(outside), str(former / FOLDER / "link"))
    _winapi.CreateJunction(str(outside), str(former / "link"))

    def theirs():
        return sorted((path.relative_to(outside).as_posix(), path.read_text() if path.is_file() else None) for path in outside.rglob("*"))

    before = theirs()
    assert desk.move() is None and desk.products() == WHOLE
    assert theirs() == before and len(before) == 4
    assert sorted(path.name for path in desk.drive.rglob("*")) == sorted(
        ["job-1", FOLDER, "memorive-storage.json", *(name for name, _data in TEXTS.values())])
    assert [path.relative_to(former).as_posix() for path in sorted(former.glob("*")) + sorted((former / FOLDER).glob("*"))] == [
        FOLDER, "link", f"{FOLDER}/link"]  # the products are cleared, the junctions stay
    assert (former / "link" / "a.txt").read_text() == (former / FOLDER / "link" / "a.txt").read_text() == "mine"

    move = desk.move(BUILT_IN)  # what stayed there is not written into
    assert (move["state"], move["error"]) == ("FAILED", "STORAGE_TARGET_EXISTS") and desk.products() == WHOLE
    (former / "link").rmdir()
    (former / FOLDER / "link").rmdir()
    assert desk.move(BUILT_IN) is None and desk.products() == WHOLE
    assert desk.places.products("job-1") == former and not (desk.drive / "job-1").exists()
    assert theirs() == before


def test_a_folder_of_another_is_not_written_into(desk):
    (desk.drive / "job-1" / FOLDER).mkdir(parents=True)
    (desk.drive / "job-1" / FOLDER / "[Card] Paper.md").write_bytes(b"# Another")
    move = desk.move()
    assert (move["state"], move["error"]) == ("FAILED", "STORAGE_TARGET_EXISTS")
    assert desk.places.products("job-1") == desk.places.products_in_data("job-1") and desk.products() == WHOLE
    assert (desk.drive / "job-1" / FOLDER / "[Card] Paper.md").read_bytes() == b"# Another"


def test_a_folder_that_cannot_be_listed_is_not_taken_as_empty(desk, monkeypatch):
    def refuse(folder, onerror=None, **_):
        onerror(PermissionError(folder))
        return iter(())

    with monkeypatch.context() as patch:
        patch.setattr(files.os, "walk", refuse)
        assert desk.move()["state"] == "FAILED"
    assert desk.places.products("job-1") == desk.places.products_in_data("job-1") and desk.products() == WHOLE


def test_a_virus_scanner_at_the_copy_is_waited_for(desk, monkeypatch):
    real, calls = Path.rename, []

    def rename(self, target):
        if self.is_dir() and self.name.endswith(".moving"):
            calls.append(1)
            if len(calls) < 3:
                raise PermissionError(self)
        return real(self, target)

    monkeypatch.setattr(Path, "rename", rename)
    assert desk.move() is None and len(calls) == 3 and desk.products() == WHOLE


def test_a_copy_that_differs_is_not_taken(desk, monkeypatch):
    real = files.sha256_of
    monkeypatch.setattr(files, "sha256_of", lambda file: "0" * 64 if ".moving" in str(file) else real(file))
    move = desk.move()
    assert (move["state"], move["error"]) == ("FAILED", "STORAGE_COPY_DIFFERS")
    assert desk.places.products("job-1") == desk.places.products_in_data("job-1")
    assert [path.name for path in desk.drive.iterdir()] == ["memorive-storage.json"]


# ── the copies in the data ──

def test_a_job_gets_its_copies_back(desk):
    desk.move()
    desk.copies.fetch(PAPER)
    assert desk.inbox_file.read_bytes() == PDF
    assert {path.name: path.read_bytes() for path in desk.working_copy.iterdir()} == dict(TEXTS.values())
    desk.copies.fetch(PAPER)  # again: nothing to do
    assert sorted(path.name for path in desk.working_copy.parent.iterdir()) == [desk.working_copy.name]


def test_an_interrupted_fetch_leaves_no_half_original(desk, monkeypatch):
    desk.move()
    with monkeypatch.context() as patch:
        patch.setattr(files, "sha256_of", lambda file: (_ for _ in ()).throw(KeyboardInterrupt()))
        patch.setattr(Path, "unlink", lambda *_, **__: None)  # the power went
        with pytest.raises(KeyboardInterrupt):
            desk.copies.fetch(PAPER)
    assert not desk.inbox_file.exists() and len(list(desk.inbox_file.parent.iterdir())) == 1
    desk.mover.remove_remains()
    assert list(desk.inbox_file.parent.iterdir()) == []
    desk.copies.fetch(PAPER)
    assert desk.inbox_file.read_bytes() == PDF


def test_a_copy_never_takes_the_place_of_a_file(tmp_path):
    (tmp_path / "source").write_bytes(b"new")
    (tmp_path / "target").write_bytes(b"old")
    with pytest.raises(FileExistsError):
        files.copy_file(tmp_path / "source", tmp_path / "target")
    assert (tmp_path / "target").read_bytes() == b"old" and len(list(tmp_path.iterdir())) == 2


def test_the_working_copy_gets_the_name_the_registry_has(desk):
    """The registry refuses a paper id in another folder; titles of products and working copies can differ."""
    registered = desk.working_copy.parent / f"[DOC_{PAPER[:16]}] Registered title"
    (desk.working / "paper_id_registry.yaml").write_text(
        f"DOC_{PAPER[:16]}:\n  folder: 'G:\\before\\文献库\\{registered.name}'\n", encoding="utf-8")
    desk.move()
    desk.copies.fetch(PAPER)
    assert [path.name for path in desk.working_copy.parent.iterdir()] == [registered.name]


def test_without_its_drive_a_job_does_not_start(desk):
    desk.move()
    desk.unplug()
    with pytest.raises(StorageOffline, match="STORAGE_LOCATION_OFFLINE"):
        desk.copies.fetch(PAPER)
    assert not desk.inbox_file.exists() and not desk.working_copy.exists()


def test_a_paper_in_the_data_keeps_its_copies(desk):
    desk.copies.clear(PAPER, {"job-1": "SUCCEEDED"})
    assert desk.inbox_file.exists() and desk.working_copy.exists()
    desk.copies.check_reachable(PAPER)


@pytest.mark.parametrize("name, data", [
    ("[Chunks] Paper.jsonl", b'{"chunk": "another"}\n'), ("my notes.txt", b"mine"), ("[RawMD] Copy.md", b"# Raw")])
def test_a_working_copy_that_is_not_what_was_delivered_is_kept(desk, name, data):
    (desk.working_copy / name).write_bytes(data)
    before = {path.name: path.read_bytes() for path in desk.working_copy.iterdir()}
    desk.move()
    assert {path.name: path.read_bytes() for path in desk.working_copy.iterdir()} == before


def test_the_card_of_an_earlier_job_does_not_keep_a_working_copy(desk):
    (desk.working_copy / "[Card] Paper.md").write_bytes(b"# Earlier card")
    desk.move()
    assert not desk.working_copy.exists()


def test_a_working_copy_in_use_is_cleared_whole_or_not_at_all(desk):
    """A part of it would be converted again, with other text than the vectors have."""
    with (desk.working_copy / "[Chunks] Paper.jsonl").open("rb"):
        desk.move()
        assert {path.name for path in desk.working_copy.iterdir()} == {name for name, _data in TEXTS.values()}
    desk.mover.look(PAPER)
    desk.work_off()
    assert not desk.working_copy.exists()


def test_another_original_in_the_inbox_is_kept(desk):
    desk.inbox_file.write_bytes(b"%PDF another")
    desk.move()
    assert desk.inbox_file.read_bytes() == b"%PDF another"


def test_a_layout_is_cleared_once_it_is_published(desk):
    candidate = desk.places.job("job-1") / "structure-candidate"
    for folder in (candidate, desk.places.products_in_data("job-1") / FOLDER / "structure"):
        folder.mkdir(parents=True)
        for name, data in {"bundle.json": b"{}", "Original.pdf": PDF, "structure.json": b"[]"}.items():
            (folder / name).write_bytes(data)
    desk.move()
    assert not candidate.exists() and (desk.drive / "job-1" / FOLDER / "structure" / "Original.pdf").read_bytes() == PDF


def test_a_layout_that_is_not_published_stays(desk):
    candidate = desk.places.job("job-1") / "structure-candidate"
    candidate.mkdir(parents=True)
    (candidate / "bundle.json").write_bytes(b"{}")
    desk.move()
    assert (candidate / "bundle.json").exists()


# ── the document worker and the inbox ──

def test_a_paper_that_is_moved_does_not_start_a_job(desk, tmp_path):
    from memorive.documents.workflow.worker import CoreVerticalWorker
    item = {"item_id": "item", "content_sha256": PAPER, "source_kind": "picker"}
    intents = []
    inbox = SimpleNamespace(store=SimpleNamespace(list_intents=lambda _state: intents, read_item=lambda _id: item))
    worker = CoreVerticalWorker(facade=desk, inbox=inbox, profile_root=desk.profile.profile_root,
                                workflow_snapshot_provider=dict, executor=None)
    with worker.paper_at_rest(PAPER) as at_rest:
        assert at_rest
        intents.append({"intent_id": "intent", "item_id": "item"})
        assert worker._claim_pending_intent()["status"] == "IDLE"
        with worker.paper_at_rest(PAPER) as again:
            assert not again
    with worker.paper_at_rest(PAPER) as at_rest:
        assert not at_rest  # the job is about to start
    intent, claimed = worker._claim_pending_intent()
    assert claimed is item
    intents.clear()
    with worker.paper_at_rest(PAPER) as at_rest:
        assert not at_rest  # it is at work


def test_a_run_is_not_repeated_while_the_drive_is_away(desk):
    """It is refused before a job is made of it."""
    from memorive.documents.workflow.contracts import Core_NODE_IDS
    from memorive.documents.workflow.worker import CoreVerticalWorker, _CheckpointStore
    desk.move()
    desk.unplug()
    folder = desk.places.job("job-1")
    folder.mkdir(parents=True, exist_ok=True)
    node = Core_NODE_IDS[0]
    request = {"request_id": "r1", "predecessor_job_id": "job-1", "resume_from_node_id": node, "item_id": "item",
               "workflow_config": {}}
    desk.jobs["job-1"].update(control_state="SUCCEEDED", request={"resolved_task_input": {"item_id": "item", "content_sha256": PAPER}},
                              snapshots={"workflow_definition": {"content": {"nodes": [{"node_id": n} for n in Core_NODE_IDS]}},
                                         "resolved_task_input": {"content": {"content_sha256": PAPER}}})
    updates = []
    worker = CoreVerticalWorker(
        facade=desk, profile_root=desk.profile.profile_root, workflow_snapshot_provider=dict, executor=None,
        inbox=SimpleNamespace(store=SimpleNamespace(read_item=lambda _id: {"job_id": "job-1", "content_sha256": PAPER})),
        task_control_store=SimpleNamespace(next_rollback_request=lambda: request,
                                           update_rollback=lambda _id, **row: updates.append(row)))
    worker.mover = desk.mover
    _CheckpointStore(folder, Core_NODE_IDS).complete(node)
    result = worker._prepare_pending_rollback()
    assert (result["status"], result["reason_code"]) == ("ROLLBACK_REQUEST_FAILED", "STORAGE_LOCATION_OFFLINE")
    assert updates[0]["successor_job_id"] is None


@pytest.fixture
def inbox(tmp_path):
    from memorive.documents.inbox import InboxController
    (tmp_path / "source").mkdir()
    (tmp_path / "source" / "paper.md").write_text("the paper", encoding="utf-8")
    return InboxController(source_roots=[tmp_path / "source"], data_root=tmp_path / "inbox", include_sample_projection=False)


def test_a_moved_paper_is_not_imported_a_second_time(inbox, tmp_path):
    """It would be processed, and paid for, again."""
    paper = tmp_path / "source" / "paper.md"
    item = inbox.import_paths([paper], request_id="first")["items"][0]["item"]
    inbox.path_of(item["bound_locator"]).unlink()  # cleared
    looked = []
    inbox.mover = SimpleNamespace(copies=SimpleNamespace(elsewhere=lambda sha256: sha256 == item["content_sha256"]),
                                  look=looked.append)
    again = inbox.import_paths([paper], request_id="second")["items"][0]["item"]
    assert (again["state"], again["duplicate_of"]) == ("DEDUPLICATED", item["item_id"])
    assert looked == [item["content_sha256"]]  # the copy the import made is cleared


def test_a_moved_paper_whose_job_runs_again_is_no_error_in_the_inbox(inbox, tmp_path):
    item = inbox.import_paths([tmp_path / "source" / "paper.md"], request_id="first")["items"][0]["item"]
    inbox.path_of(item["bound_locator"]).unlink()
    inbox.mover = SimpleNamespace(copies=SimpleNamespace(elsewhere=lambda sha256: True))
    assert inbox.refresh()["changed_item_ids"] == []
    inbox.mover = None
    assert inbox.refresh()["changed_item_ids"] == [item["item_id"]]


@pytest.mark.parametrize("default, chosen, belongs", [
    ("drive", None, "drive"), ("drive", BUILT_IN, BUILT_IN), (BUILT_IN, "drive", "drive"), (BUILT_IN, None, BUILT_IN),
    (BUILT_IN, "loc-removed", BUILT_IN)])
def test_a_paper_goes_where_it_was_imported_for(inbox, desk, tmp_path, default, chosen, belongs):
    """It waits in the data until it is processed."""
    ids = {"drive": desk.location.id}
    desk.storage.set_default(ids.get(default, default))
    desk.storage.set_import_to(desk.location.id)  # an import that names no location goes to the default one
    inbox.mover = desk.mover
    desk.copies.inbox = inbox
    item = inbox.import_paths([tmp_path / "source" / "paper.md"], request_id="first",
                              storage_location=ids.get(chosen, chosen))["items"][0]["item"]
    assert item["state"] == "QUEUED" and inbox.path_of(item["bound_locator"]).is_file()
    assert inbox.item_detail(item["item_id"])["storage_location"] == ids.get(belongs, belongs)
    assert inbox.projection()["cards"][0]["storage_location"] == ids.get(belongs, belongs)
    moves = desk.service.call("storage.moves", {})["moves"]
    assert [(move["paper"], move["state"], move["display_name"]) for move in moves] == (
        [(item["content_sha256"], "WAITING", "paper.md")] if belongs == "drive" else [])


def test_a_paper_imported_for_a_drive_that_is_away_is_processed_and_waits(inbox, desk, tmp_path):
    inbox.mover = desk.mover
    item = inbox.import_paths([tmp_path / "source" / "paper.md"], request_id="first",
                              storage_location=desk.location.id)["items"][0]["item"]
    sha256 = item["content_sha256"]
    desk.unplug()
    desk.add_job("job-9")  # it was processed meanwhile
    desk.jobs["job-9"]["source_sha256"] = sha256
    desk.mover.job_ended(sha256)
    desk.work_off()
    assert desk.service.call("storage.moves", {})["moves"][0]["state"] == "OFFLINE"
    assert desk.places.products("job-9") == desk.places.products_in_data("job-9")
    desk.plug_in()
    desk.work_off()
    assert desk.places.products("job-9").samefile(desk.drive / "job-9")


def test_another_choice_can_be_made_until_it_is_moved(inbox, desk, tmp_path):
    inbox.mover = desk.mover
    item = inbox.import_paths([tmp_path / "source" / "paper.md"], request_id="first",
                              storage_location=desk.location.id)["items"][0]["item"]
    desk.service.call("storage.move", {"papers": [item["content_sha256"]], "location_id": BUILT_IN})
    assert inbox.item_detail(item["item_id"])["storage_location"] == BUILT_IN
    from memorive.documents.inbox.contracts import InboxError
    with pytest.raises(InboxError, match="INBOX_STORAGE_LOCATION_INVALID"):
        inbox.import_paths([tmp_path / "source" / "paper.md"], request_id="second", storage_location="not an id/..")


def test_a_paper_taken_out_of_the_inbox_is_on_its_way_nowhere(inbox, desk, tmp_path):
    inbox.mover = desk.mover
    item = inbox.import_paths([tmp_path / "source" / "paper.md"], request_id="first",
                              storage_location=desk.location.id)["items"][0]["item"]
    inbox.soft_delete([item["item_id"]], operation_id="ui-delete")
    assert desk.service.call("storage.moves", {})["moves"] == []
    inbox.undo()
    assert inbox.item_detail(item["item_id"])["storage_location"] == desk.location.id
    inbox.redo()
    assert desk.service.call("storage.moves", {})["moves"] == []


def test_taking_a_moved_paper_out_of_the_inbox_can_be_undone_and_repeated(inbox, tmp_path):
    """Its original was cleared: there is no file to put away."""
    item = inbox.import_paths([tmp_path / "source" / "paper.md"], request_id="first")["items"][0]["item"]
    inbox.path_of(item["bound_locator"]).unlink()
    inbox.soft_delete([item["item_id"]], operation_id="ui-delete")
    inbox.undo()
    assert inbox.redo()["removed_item_ids"] == [item["item_id"]]
    assert inbox.store.read_item(item["item_id"])["state"] == "TRASHED"


def test_a_processed_paper_taken_out_of_the_inbox_is_moved(inbox, desk, tmp_path):
    inbox.mover = desk.mover
    item = inbox.import_paths([tmp_path / "source" / "paper.md"], request_id="first",
                              storage_location=desk.location.id)["items"][0]["item"]
    desk.add_job("job-9")
    desk.jobs["job-9"]["source_sha256"] = item["content_sha256"]
    inbox.soft_delete([item["item_id"]], operation_id="ui-delete")
    desk.mover.look(item["content_sha256"])
    desk.work_off()
    assert desk.places.products("job-9").samefile(desk.drive / "job-9")


# ── the structure page ──

@pytest.fixture
def structure(desk):
    """The page layout of job-1, made and published."""
    import shutil
    from memorive.documents.processing.document_structure.desktop import StructureDesktop
    working = desk.root / "made of"
    working.mkdir()
    text_pdf(working / "[PDF] Paper.pdf", "Samples were incubated at 37 C for 20 minutes.")
    (working / "[RawMD] Paper.md").write_text("Samples were incubated at 37 C for 20 minutes.\n", encoding="utf-8")
    page = StructureDesktop(desk.places.jobs, desk.places)
    entry = page.prepare(SimpleNamespace(job_id="job-1", run_root=desk.places.job("job-1"), source_name="Paper", attempt_id="a1",
                                         workflow_config={"document_structure": {"mode": "native"}}), working)
    assert entry["status"] == "CANDIDATE_NOT_ADMITTED"
    shutil.copytree(desk.places.job("job-1") / "structure-candidate", desk.places.products_in_data("job-1") / FOLDER / "structure")
    return page, working


def test_the_structure_page_does_not_need_the_working_copy(structure):
    import shutil
    page, working = structure
    pdf = (working / "[PDF] Paper.pdf").read_bytes()
    shutil.rmtree(working)
    inspected = page.inspect("job-1")
    block = inspected["blocks"][0]["block_id"]
    assert page.show("job-1", block)["page_image"]
    assert Path(page.original("job-1")["path"]).read_bytes() == pdf
    page.confirm("job-1", block, inspected["job"]["structure_id"], "checked", "op-1")
    assert page.numeric_review("job-1")["structure_id"] == inspected["job"]["structure_id"]


def test_the_structure_page_opens_the_layout_of_a_moved_paper(structure, desk):
    page, _working = structure
    before = page.inspect("job-1")
    desk.move()
    assert not (desk.places.job("job-1") / "structure-candidate").exists()
    assert page.inspect("job-1") == before
    assert Path(page.original("job-1")["path"]).parent.samefile(desk.drive / "job-1" / FOLDER / "structure")
    desk.unplug()
    desk.storage._online.clear()
    with pytest.raises(ValueError, match="STORAGE_LOCATION_OFFLINE"):
        page.inspect("job-1")


# ── the mover's thread ──

def test_the_thread_moves_what_is_asked_and_ends(desk):
    stopping = threading.Event()
    thread = threading.Thread(target=desk.mover.run, args=(stopping,))
    thread.start()
    try:
        desk.service.call("storage.move", {"papers": [PAPER], "location_id": desk.location.id})
        for _ in range(100):
            if desk.storage.of_job("job-1") is not None and not desk.service.call("storage.moves", {})["moves"]:
                break
            stopping.wait(.05)
    finally:
        stopping.set()
        thread.join(5)
    assert not thread.is_alive() and desk.products() == WHOLE and desk.places.products("job-1").samefile(desk.drive / "job-1")


def test_one_paper_that_fails_does_not_keep_the_others(desk):
    real = desk.papers.all
    other = "B" * 64
    desk.papers.all = lambda: {**real(), other: {"job-lost": "SUCCEEDED"}}
    with desk.storage.writing() as db:
        db.execute("INSERT INTO papers VALUES(?, ?)", (other, desk.location.id))
        db.execute("INSERT INTO products VALUES('job-lost', ?, 'loc-gone', 1)", (other,))
    desk.mover.look(other)
    desk.move()
    assert desk.places.products("job-1").samefile(desk.drive / "job-1")


@pytest.mark.parametrize("papers, location, error", [
    (["x"], BUILT_IN, "STORAGE_PARAMS_INVALID"), ([PAPER], "loc-unknown", "STORAGE_LOCATION_UNKNOWN")])
def test_a_move_that_cannot_be_asked_for(desk, papers, location, error):
    with pytest.raises(ValueError, match=error):
        desk.service.call("storage.move", {"papers": papers, "location_id": location})
    assert desk.storage.register().papers == {}


def test_papers_on_their_way_to_a_location_that_is_removed_stay(desk):
    desk.busy.add(PAPER)
    desk.move()
    desk.service.call("storage.remove", {"location_id": desk.location.id})
    assert desk.storage.register().papers == {}
    desk.busy.clear()
    desk.mover.look(PAPER)
    assert desk.work_off() is None and desk.products() == WHOLE


def test_a_copy_cut_off_before_its_name_reached_the_disk_is_made_again_from_where_it_came_from(desk, monkeypatch):
    """The register says the paper is on the drive, the products are still in the data, and the copy there is short."""
    with monkeypatch.context() as patch:
        patch.setattr(desk.mover, "_clear", lambda *_: None)  # the power went before the data was cleared
        desk.move()
    lose_the_names(desk.places.products("job-1"))
    (remain,) = [p for p in desk.drive.iterdir() if p.name.endswith(".moving")]
    cut = sorted((remain / FOLDER).iterdir())[0]
    cut.write_bytes(cut.read_bytes()[: len(cut.read_bytes()) // 2])

    desk.mover.remove_remains()

    assert desk.products() == WHOLE
    assert not [p for p in desk.drive.iterdir() if p.name.endswith(".moving")]


def test_a_move_whose_register_cannot_be_put_back_keeps_the_copy_and_the_next_start_takes_it(desk, monkeypatch):
    """The commit fails after library/locations.json was written, and the disk is too full to put the file back."""
    import sqlite3
    from memorive.platform.records import lines

    real_listing = desk.storage.write_listing

    def written_then_commit_fails(db):
        real_listing(db)
        raise sqlite3.OperationalError("disk I/O error")

    def full(*_args, **_kwargs):
        raise OSError("the data drive is full")

    desk.mover.send([PAPER], desk.location.id)
    with monkeypatch.context() as patch:
        patch.setattr(desk.storage, "write_listing", written_then_commit_fails)
        patch.setattr(lines, "write_atomic", full)  # what would put the file back
        assert desk.work_off()["error"] == "STORAGE_LISTING_AHEAD"
    assert (desk.drive / "job-1").is_dir()  # what the file says is kept

    assert desk.storage.bring_up_to_file() == "restored"
    assert desk.places.products("job-1").samefile(desk.drive / "job-1") and desk.products() == WHOLE
