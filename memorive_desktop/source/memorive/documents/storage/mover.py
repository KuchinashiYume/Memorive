"""Moving papers to the location they belong in: named so by the register, or where earlier products
already are. A paper moves when no job of it is at work and one succeeded: all its jobs' products
are copied and compared, one register transaction switches them, then the old folders are cleared
of what equals the new. Wherever it stops, the register names the place that holds.
The desktop service runs one PaperMover; run() is its thread.
"""
from __future__ import annotations

from pathlib import Path
import shutil
import threading
import time
from typing import Any, Mapping

from memorive.documents.storage.copies import PaperCopies
from memorive.documents.storage.files import TEMPORARY, clear, copy_folder, files_in, final_name, remove_folder, sha256_of
from memorive.documents.storage.papers import ENDED, PaperJobs
from memorive.platform.folders import BUILT_IN, MaterialPlaces, StorageError

SPARE_BYTES = 64 * 1024 * 1024  # left free in a location
WAITING, COPYING, OFFLINE, NO_SPACE, FAILED = "WAITING", "COPYING", "OFFLINE", "NO_SPACE", "FAILED"


class _Stopped(Exception):
    """The user stopped the move, or removed the location."""


class PaperMover:
    def __init__(self, places: MaterialPlaces, papers: PaperJobs, copies: PaperCopies, worker: Any):
        self.places = places
        self.storage = places.storage
        self.papers = papers
        self.copies = copies
        self.worker = worker  # keeps the jobs of a paper from starting (paper_at_rest)
        self.states: dict[str, dict[str, Any]] = {}  # sha256: what the window shows of a move
        self._names: dict[str, str] = {}  # sha256: what the window calls a paper
        self._due: dict[str, float] = {}  # sha256: when to look at the paper
        self._stopped: set[str] = set()
        self._connected: set[str] = set()  # locations that were looked at since they are online
        self._wake = threading.Condition()
        self.merging: dict[str, Any] | None = None  # what the window shows of merging the copies of originals

    # ── what the service asks ──

    def look(self, *papers: str) -> None:
        with self._wake:
            self._due.update(dict.fromkeys(papers, 0.0))
            self._wake.notify_all()

    def job_ended(self, sha256: str) -> None:
        if sha256 and self.storage.register().locations:
            self.look(sha256)

    def send(self, papers: list[str], location_id: str) -> None:
        """One after another, each when no job of it is at work; an unprocessed paper goes after processing."""
        register = self.storage.register()
        if location_id != BUILT_IN and (
                location_id not in register.locations or register.locations[location_id].removed):
            raise StorageError("STORAGE_LOCATION_UNKNOWN")
        with self.storage.writing() as db:
            db.executemany("INSERT OR REPLACE INTO papers VALUES(?, ?)", [(paper, location_id) for paper in papers])
        self.look(*papers)

    def imported(self, sha256: str, chosen: str | None) -> None:
        """chosen: the user's location, or None for the default."""
        register = self.storage.register()
        target = register.default if chosen is None else chosen
        if target != register.of_paper(sha256) and target in {BUILT_IN, *register.locations} and (
                target == BUILT_IN or not register.locations[target].removed):
            self.send([sha256], target)

    def dropped(self, sha256: str) -> None:
        """An unprocessed paper dropped from the inbox is going nowhere."""
        if sha256 in self.storage.register().papers and "SUCCEEDED" not in self.papers.all().get(sha256, {}).values():
            self.stop(sha256)

    def belongs(self, sha256: str) -> str:
        register = self.storage.register()
        return register.papers.get(sha256, register.of_paper(sha256))

    def name_of(self, sha256: str) -> str:
        """Also for a paper that has no library row yet."""
        if not self._names.get(sha256):  # the window asks each second
            self._names[sha256] = self.copies.name_of(sha256) or self.papers.name_of(sha256)
        return self._names[sha256]

    def merge_originals(self) -> dict[str, Any]:
        """Runs in run()'s thread; papers with a job at work are left and counted."""
        with self._wake:
            if self.merging is None or self.merging["state"] != COPYING:
                self.merging = {"state": WAITING, "papers": 0, "linked": 0, "bytes": 0, "left": 0, "busy": 0}
            self._wake.notify_all()
            return dict(self.merging)

    def stop(self, sha256: str) -> None:
        """A copy that has begun ends and is removed."""
        with self.storage.writing() as db:
            db.execute("DELETE FROM papers WHERE sha256=?", (sha256,))
        self._stopped.add(sha256)
        self.states.pop(sha256, None)

    def run(self, stopping: threading.Event) -> None:
        started, look_at_drives = False, 0.0
        while not stopping.is_set():
            try:
                if not started and self.storage.register().locations:
                    self.remove_remains()
                    register = self.storage.register()
                    self.look(*register.papers, *(paper for paper, _location, _bytes in register.products.values()),
                              *(self.papers.paper_of(job) for job, _location in register.cleanups))
                started = True
                if self.merging is not None and self.merging["state"] == WAITING:
                    self._merge_all(stopping)
                with self._wake:
                    now = time.monotonic()
                    due = [paper for paper, when in self._due.items() if when <= now]
                    if not due and now < look_at_drives:
                        self._wake.wait(1)
                        continue
                look_at_drives = now + 15
                self.work_off(due, stopping)
            except Exception:  # the register or the jobs could not be read: the program is closing, or busy
                stopping.wait(10)

    def work_off(self, due: list[str], stopping: threading.Event) -> None:
        self._look_at_drives()
        with self._wake:
            for paper in due:  # a job of it that ends from now on makes it due again: the jobs are read once
                self._due.pop(paper, None)
        jobs: dict[str, dict[str, str]] | None = None
        for place, paper in enumerate(due):
            if stopping.is_set():
                return
            state = self.states.get(paper)
            if state is not None and state["state"] == OFFLINE and not self._reachable(state["waits_for"]):
                again = 15  # no need to read the jobs
            else:
                try:
                    jobs = self.papers.all() if jobs is None else jobs
                except Exception:
                    self.look(*due[place:])
                    raise
                try:
                    again = self.step(paper, jobs.get(paper, {}))
                except Exception as error:  # one paper must not keep the others from moving
                    again = self._failed(paper, error)
            if again is not None:
                with self._wake:
                    self._due.setdefault(paper, time.monotonic() + again)

    # ── one paper ──

    def step(self, sha256: str, jobs: Mapping[str, str]) -> float | None:
        """Moves a paper if needed and clears what it left elsewhere. Returns the seconds until the next look,
        or None to wait for an event.
        """
        target = self.belongs(sha256)
        if target == BUILT_IN and self.storage.register().of_paper(sha256) == BUILT_IN and not self._to_clear(jobs):
            self._settled(sha256, target)
            return None
        with self.worker.paper_at_rest(sha256) as at_rest:
            if not at_rest or not all(state in ENDED for state in jobs.values()) or "SUCCEEDED" not in jobs.values():
                self._show(sha256, target, WAITING)  # until a job of it ends
                return None
            moving = {job: folder for job in jobs if (folder := self._folder_to_move(job, target)) is not None}
            if moving:
                return self._move(sha256, target, jobs, moving)
            self._settled(sha256, target)
            return self._clear(sha256, jobs)

    def _merge_all(self, stopping: threading.Event) -> None:
        merging = self.merging
        merging["state"] = COPYING
        try:
            for sha256, jobs in self.papers.all().items():
                if stopping.is_set():
                    break
                with self.worker.paper_at_rest(sha256) as at_rest:
                    if not at_rest or not all(state in ENDED for state in jobs.values()):
                        merging["busy"] += 1
                        continue
                    try:
                        for key, value in self.copies.merge_originals(sha256).items():
                            merging[key] += value
                    except Exception:  # its jobs or products could not be read; the others go on
                        merging["left"] += 1
                merging["papers"] += 1
        finally:
            merging["state"] = "DONE" if not stopping.is_set() else WAITING

    def _folder_to_move(self, job: str, target: str) -> Path | None:
        row = self.storage.register().products.get(job)
        if (row[1] if row else BUILT_IN) == target:
            return None
        folder = self.places.products(job)
        if row is None and (not folder.is_dir() or not files_in(folder)):
            return None  # a job that delivered nothing
        return folder

    def _move(self, sha256: str, target: str, jobs: Mapping[str, str], moving: Mapping[str, Path]) -> float | None:
        self._stopped.discard(sha256)
        locations = self.storage.register().locations
        away = next((location for location in (target, *map(self._location, moving))
                     if location != BUILT_IN and not self._reachable(location)), None)
        if away is not None:
            self._show(sha256, target, OFFLINE, waits_for=away)
            return 15
        sizes = {job: sum(file.stat().st_size for file in files_in(folder).values()) for job, folder in moving.items()}
        total = sum(sizes.values())
        root = locations[target].path if target != BUILT_IN else self.places.jobs
        if shutil.disk_usage(root).free < total + SPARE_BYTES:
            self._show(sha256, target, NO_SPACE, total=total)
            return 60
        self._show(sha256, target, COPYING, total=total)
        targets = {job: self.places.products_in_data(job) if target == BUILT_IN else locations[target].products(job)
                   for job in moving}
        try:
            if target == BUILT_IN:
                self.copies.fetch(sha256)  # a paper in the data has its original and its working copy there
            for job, folder in moving.items():
                self._copy(sha256, job, folder, targets[job])
            self._switch(sha256, target, sizes)
        except StorageError as error:
            if error.code != "STORAGE_LISTING_AHEAD":
                self._undo_copies(sha256, target, jobs, moving, targets)
            # Else the register's file says the products are at the target and the next start takes it: the
            # copies stay where the file says, and the former place is cleared only after that start.
            raise
        except Exception:  # what was brought there before would stay
            self._undo_copies(sha256, target, jobs, moving, targets)
            raise
        self._settled(sha256, target)
        again = self._clear(sha256, jobs)
        try:
            self.copies.merge_originals(sha256)  # the copies brought to one drive become one file again
        except Exception as error:  # the move is done; the copies stay as they are
            try:
                from memorive.platform.logs import log_error
                log_error("PaperMover", "移动后合并副本失败(移动已完成,副本保持原样)",
                          context={"step": "merge_originals", "error": type(error).__name__})
            except Exception:  # a log that cannot be written changes nothing of the move
                pass
        return again

    def _undo_copies(self, sha256: str, target: str, jobs: Mapping[str, str], moving: Mapping[str, Path],
                     targets: Mapping[str, Path]) -> None:
        for job, folder in moving.items():
            if self._location(job) != target:
                clear(targets[job], [folder])
        if target == BUILT_IN:
            self.copies.clear(sha256, jobs)

    def _switch(self, sha256: str, target: str, sizes: Mapping[str, int]) -> None:
        with self.storage.writing() as db:
            if target != BUILT_IN and not db.execute("SELECT 1 FROM locations WHERE id=? AND removed=0", (target,)).fetchone():
                raise _Stopped  # it was removed while the paper was copied
            for job in sizes:
                former = self._location(job)
                if target == BUILT_IN:
                    db.execute("DELETE FROM products WHERE job_id=?", (job,))
                else:
                    db.execute("INSERT OR REPLACE INTO products VALUES(?, ?, ?, ?)", (job, sha256, target, sizes[job]))
                db.execute("INSERT OR IGNORE INTO cleanups VALUES(?, ?)", (job, former))
                db.execute("DELETE FROM cleanups WHERE job_id=? AND location=?", (job, target))
            db.execute("DELETE FROM papers WHERE sha256=? AND location=?", (sha256, target))

    def _copy(self, sha256: str, job: str, source: Path, target: Path) -> None:
        def copied(size: int) -> None:
            if sha256 in self._stopped:
                raise _Stopped
            self.states[sha256]["copied"] += size

        if target.is_dir():
            # Left when a paper was moved away from here, or a copy that was whole before the register was written.
            clear(target, [source])
            if target.is_dir():
                raise StorageError("STORAGE_TARGET_EXISTS")
        target.parent.mkdir(parents=True, exist_ok=True)
        copy_folder(source, target, copied)

    def _failed(self, sha256: str, error: Exception) -> float | None:
        if isinstance(error, _Stopped):
            self.states.pop(sha256, None)
            return None
        code = error.code if isinstance(error, StorageError) else type(error).__name__
        self._show(sha256, self.belongs(sha256), FAILED, error=code)
        return 600

    # ── clearing ──

    def _clear(self, sha256: str, jobs: Mapping[str, str]) -> float | None:
        left = False
        for job, location in self._to_clear(jobs):
            if self._location(job) == location:  # it went back there
                gone = True
            elif location != BUILT_IN and not self._reachable(location) or self.places.offline(job):
                gone = False
            else:
                gone = clear(self._folder(job, location), [self.places.products(job)])
                left = left or not gone
            if gone:
                with self.storage.writing() as db:
                    db.execute("DELETE FROM cleanups WHERE job_id=? AND location=?", (job, location))
        if any(self._location(job) != BUILT_IN for job in jobs):
            self.copies.clear(sha256, jobs)
        return 300 if left else None  # a file was open

    def _to_clear(self, jobs: Mapping[str, str]) -> list[tuple[str, str]]:
        return [(job, location) for job, location in self.storage.register().cleanups if job in jobs]

    def remove_remains(self) -> None:
        """Interrupted copies have folder names of their own."""
        self.copies.remove_remains()
        for folder in self.places.jobs.glob("*/*" + TEMPORARY):
            self._remove_remain(folder, folder.parent.name, BUILT_IN)
        self._connected.clear()
        self._look_at_drives()

    def _look_at_drives(self) -> None:
        for location in self.storage.register().locations.values():
            if not self.storage.online(location, now=True):
                self._connected.discard(location.id)
            elif location.id not in self._connected:
                try:
                    for folder in location.products("x").parent.glob("*" + TEMPORARY):
                        self._remove_remain(folder, final_name(folder).name, location.id)
                except OSError:  # the drive went, or a file is open: the next time
                    continue
                self._connected.add(location.id)

    def _remove_remain(self, folder: Path, job: str, location: str) -> None:
        final = final_name(folder)
        if self._location(job) == location and not final.exists() and job in self._known_jobs():
            # Old-location cleanup is per file: the former folder can still exist when
            # the only copies of several products are already in this staging folder.
            for file in files_in(folder).values():
                if file.name.endswith(TEMPORARY) and not final_name(file).exists():
                    file.rename(final_name(file))
            source = self._former_folder(job, location)
            if source is not None:
                from memorive.documents.storage.files import copy_file, remove_file

                recorded = {path.relative_to(final.resolve()).as_posix(): digest
                            for path, digest in self.papers.products(job).values() if digest}
                former = files_in(source)
                for name in sorted(former.keys() | recorded.keys()):
                    current = folder / name
                    expected = recorded.get(name)
                    old = former.get(name)
                    if current.is_file():
                        current_hash = sha256_of(current)
                        if expected and current_hash == expected:
                            continue
                        if not expected:
                            if current_hash == sha256_of(old):
                                continue
                            # There is no binding to decide between two different user files.
                            self._failed(self.papers.paper_of(job), StorageError("STORAGE_COPY_DIFFERS"))
                            return
                    if old is None or (expected and sha256_of(old) != expected):
                        # Neither copy supplies this registered product. Keep both for recovery.
                        self._failed(self.papers.paper_of(job), StorageError("STORAGE_COPY_DIFFERS"))
                        return
                    if current.exists() and not remove_file(current):
                        raise PermissionError(current)
                    copy_file(old, current, expected)
            folder.rename(final)
        else:
            remove_folder(folder)

    def _former_folder(self, job: str, location: str) -> Path | None:
        """The products of a job where they were before the move to location, if they are there whole now."""
        for cleared_job, former in self.storage.register().cleanups:
            if cleared_job != job or former == location or (former != BUILT_IN and not self._reachable(former)):
                continue
            folder = self._folder(job, former)
            if folder.is_dir():
                return folder
        return None

    def _known_jobs(self) -> set[str]:
        return {job for jobs in self.papers.all().values() for job in jobs}

    # ── places ──

    def _location(self, job: str) -> str:
        row = self.storage.register().products.get(job)
        return row[1] if row else BUILT_IN

    def _folder(self, job: str, location: str) -> Path:
        return self.places.products_in_data(job) if location == BUILT_IN else (
            self.storage.register().locations[location].products(job))

    def _reachable(self, location: str) -> bool:
        known = self.storage.register().locations.get(location)
        return known is not None and self.storage.online(known, now=True)

    # ── what the window shows ──

    def _show(self, sha256: str, target: str, state: str, *, total: int = 0, waits_for: str | None = None,
              error: str | None = None) -> None:
        # A paper that only waits for its own jobs is not on its way unless the user sent it.
        if state != WAITING or self.storage.register().papers.get(sha256) == target:
            self.states[sha256] = {"location_id": target, "state": state, "copied": 0, "total": total,
                                   "waits_for": waits_for, "error": error}

    def _settled(self, sha256: str, target: str) -> None:
        self.states.pop(sha256, None)
        if target == self.storage.register().papers.get(sha256):
            with self.storage.writing() as db:
                db.execute("DELETE FROM papers WHERE sha256=? AND location=?", (sha256, target))


def _same_files(copy: Path, source: Path) -> bool:
    """Every source file by name, size and sha256, and nothing else."""
    try:
        made = {(Path(name).parent / final_name(file).name).as_posix() if file.name.endswith(TEMPORARY) else name: file
                for name, file in files_in(copy).items()}
        wanted = files_in(source)
        return made.keys() == wanted.keys() and all(
            made[name].stat().st_size == file.stat().st_size and sha256_of(made[name]) == sha256_of(file)
            for name, file in wanted.items())
    except OSError:
        return False
