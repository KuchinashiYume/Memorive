"""The move itself. The window makes it while its page shows it (data_location.py): what uses the data is ended first.

It waits until nothing has the data open, copies it, changes the records and starts the program anew. Until the records
are changed the data is where it was, whatever happens; afterwards the user can go back as long as the program was not
seen at the new place. If the window is closed meanwhile, the move stops there, and the next start can go on with it.
"""
from __future__ import annotations

from contextlib import ExitStack
import ctypes
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time
from typing import Any, Callable, Iterable

from data_move import former, record, switch
from data_move.check import check, incoming, unfinished_copy
from data_move.copying import DataMoveError, copy_data
from data_move.processes import users_of
from memorive.platform.windows_paths import windows_io_path
from update_startup import lock_file

STOPPING, WAITING, COPYING, SWITCHING, STARTING, NOT_SEEN, DONE, FAILED, CANCELLED = (
    "STOPPING", "WAITING", "COPYING", "SWITCHING", "STARTING", "NOT_SEEN", "DONE", "FAILED", "CANCELLED")
SEEN_WITHIN_SECONDS = 180


class Cancelled(Exception):
    pass


def environment(program: Path) -> dict[str, str]:
    """That of the program that is started anew: the window's own names folders in the data."""
    scratch = program / "data-move" / "temp"
    scratch.mkdir(parents=True, exist_ok=True)
    values = {name: value for name, value in os.environ.items() if not name.startswith("MEMORIVE_")}
    return values | {name: str(scratch) for name in ("TEMP", "TMP", "APPDATA", "LOCALAPPDATA")}


def start_program(program: Path) -> None:
    from memorive.platform.program_entry import program_file
    subprocess.Popen([str(program_file())], cwd=str(program), close_fds=True, env=environment(program))


class Move:
    """The move as the window shows it.

    keep_out: the other storage locations. stop: ends what uses the data. alone: told when this need not be the one
    window of the data any more. over: closes this window, another one of the program is open."""

    def __init__(self, program: Path, *, stop: Callable[[], None], alone: Callable[[], None], over: Callable[[], None],
                 keep_out: Iterable[Path] = (), start: Callable[[Path], None] | None = None,
                 seen_within: float = SEEN_WITHIN_SECONDS):
        self.program = program
        self._stop, self._alone, self._over = stop, alone, over
        self._keep_out = list(keep_out)
        self._start = start or start_program
        self._seen_within = seen_within
        self._cancel = threading.Event()
        self._undo = threading.Event()
        self._lock = threading.Lock()
        move = record.move_under_way(program)
        self._data, self._target = Path(move["data_root"]), Path(move["target"])
        self._shown: dict[str, Any] = {"phase": STOPPING, "from": str(self._data), "to": str(self._target), "copied": 0, "total": 0,
                                       "users": [], "error": None, "detail": None}

    # ── the page ──

    def state(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._shown)

    def cancel(self) -> None:
        self._cancel.set()

    def go_back(self) -> None:
        self._undo.set()

    def reopen(self) -> None:
        """Start the program anew; this window ends. The new one is the one window of the data from now on."""
        self._alone()
        self._start(self.program)
        self._over()

    def _show(self, **values) -> None:
        with self._lock:
            self._shown.update(values)

    # ── the move ──

    def run(self) -> None:
        try:
            with ExitStack() as held:
                held.callback(ctypes.windll.kernel32.SetThreadExecutionState, 0x80000000)
                ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)  # the computer does not go to sleep meanwhile
                self._stop()
                self._show(phase=WAITING)
                self._hold(held, self.program / "data-move.lock")
                self._hold(held, self.program / "transaction.lock")
                if (self.program / "updates").is_dir():
                    self._hold(held, self.program / "updates" / "operation.lock")
                self._hold(held, self._data / ".memorive-update.lock")
                self._alone()
                self._copy()
                self._show(phase=SWITCHING)
                self._appear()
                switch.switch(self.program)
        except Cancelled:
            drop(self.program)
            self._show(phase=CANCELLED)
            self.reopen()
        except Exception as error:  # the data is where it was; what is copied stays for another attempt
            code = getattr(error, "code", None) or (str(error) if re.fullmatch("[A-Z0-9_]+", str(error)) else type(error).__name__)
            record.advance(self.program, record.move_under_way(self.program)["stage"], error=str(code))
            self._show(phase=FAILED, error=str(code), detail=str(getattr(error, "detail", "") or getattr(error, "filename", "") or ""))
        else:
            self._see()

    def _hold(self, held: ExitStack, path: Path) -> None:
        """Wait until no other process has it."""
        while True:
            try:
                held.callback(lock_file(path, share=False))
                return
            except RuntimeError:
                self._show(users=users_of(self.program))
            if self._cancel.wait(0.5):
                raise Cancelled

    def _copy(self) -> None:
        now = check(self.program, self._data, self._target, self._keep_out)
        if now.refusals or now.target != self._target:
            refusal = now.refusals[0] if now.refusals else None
            raise DataMoveError(refusal.code if refusal else "DATA_MOVE_TARGET_NOT_EMPTY", refusal.detail if refusal else str(self._target))
        if unfinished_copy(self.program, self._target) == self._target:
            self._target.rename(incoming(self._target))  # the power went before the records were changed
        record.advance(self.program, record.COPYING, total=now.bytes, error=None)
        self._show(phase=COPYING, total=now.bytes, users=[])

        def copied(size: int) -> None:
            if self._cancel.is_set():
                raise Cancelled
            self._show(copied=self._shown["copied"] + size)

        files = copy_data(self._data, incoming(self._target), copied)
        record.advance(self.program, record.COPIED, copied=former.remember(self.program, files))

    def _appear(self) -> None:
        """The whole copy gets its name. Its files are new: a virus scanner may have one of them open."""
        if self._target.exists():
            self._target.rmdir()  # the empty folder the user chose
        for attempt in range(40):
            try:
                incoming(self._target).rename(self._target)
                return
            except PermissionError:
                if attempt == 39:
                    raise
                time.sleep(0.25)

    def _see(self) -> None:
        """Start the program at the new place and wait until its window was seen (switch.confirm)."""
        self._show(phase=STARTING)
        self._start(self.program)
        until = time.monotonic() + self._seen_within
        while record.move_under_way(self.program) is not None:
            if self._undo.is_set():
                if self._back():
                    return
                self._undo.clear()
            if time.monotonic() > until:
                self._show(phase=NOT_SEEN, users=users_of(self.program))
            time.sleep(0.3)
        self._show(phase=DONE, users=[])
        self._over()

    def _back(self) -> bool:
        """To the old place, once nothing has the new one open."""
        try:
            with ExitStack() as held:
                held.callback(lock_file(self.program / "data-move.lock", share=False))
                held.callback(lock_file(self._target / ".memorive-update.lock", share=False))
                switch.undo(self.program)
        except (RuntimeError, ValueError):  # it is open, or was seen meanwhile
            self._show(users=users_of(self.program))
            return False
        self._show(phase=CANCELLED)
        self.reopen()
        return True


def drop(program: Path) -> None:
    """Delete what was copied of a move that does not go on; the data is where it was."""
    move = record.move_under_way(program)
    if move is None or move["stage"] not in (record.REQUESTED, record.COPYING, record.COPIED):
        raise ValueError("DATA_MOVE_NOT_UNFINISHED")
    copy = unfinished_copy(program, Path(move["target"]))
    if copy is not None:
        shutil.rmtree(windows_io_path(copy), ignore_errors=True)
    record.end(program)
