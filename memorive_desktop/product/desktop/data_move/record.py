"""<program>/data-moves.json: the move that is under way, and where the data of this installation was before.

It is in the program folder, which stays where it is. An agent may still name an old place.

A move goes through these stages: REQUESTED (the window asked for it), COPYING, COPIED, SWITCHING, SWITCHED (the
program was not seen at the new place yet). Until SWITCHING the data is where it was, from SWITCHED on it is at the new
place. UNDOING: back to the old one. A move that has ended is no longer under way. The next start finishes SWITCHING
and UNDOING (switch.py), or goes back from SWITCHING to COPIED where that cannot be done; this module and that one need
nothing but the standard library for it.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import time
from typing import Any, Callable

from active_place import DATA_MOVES as FILE
from update_maintenance import write

SCHEMA = "MemoriveDataMoves-v1"
REQUESTED, COPYING, COPIED, SWITCHING, SWITCHED, UNDOING = (
    "REQUESTED", "COPYING", "COPIED", "SWITCHING", "SWITCHED", "UNDOING")
LONG = chr(92) * 2 + "?" + chr(92)  # the long Windows form of a path begins with it


def _again(use: Callable[[], Any]) -> Any:
    """The window that makes a move and the program it starts both use the record: Windows refuses it to the one while
    the other has it."""
    for attempt in range(100):
        try:
            return use()
        except PermissionError:
            if attempt == 99:
                raise
            time.sleep(0.02)


def read(program: Path) -> dict:
    try:
        value = json.loads(_again(lambda: (program / FILE).read_text(encoding="utf-8-sig")))
    except FileNotFoundError:
        return {"schema": SCHEMA, "former": [], "move": None}
    if not isinstance(value, dict) or value.get("schema") != SCHEMA:
        raise ValueError("DATA_MOVES_RECORD_INVALID")
    return value


def former_data(program: Path) -> list[Path]:
    """The folders that were the data before, the latest last."""
    return [Path(move["data_root"]) for move in read(program)["former"]]


def move_under_way(program: Path) -> dict | None:
    return read(program).get("move")


def begin(program: Path, old: Path, new: Path, **more) -> dict:
    return _save(program, dict(read(program), move=dict(more, stage=REQUESTED, data_root=str(old), target=str(new), asked_at=now())))


def advance(program: Path, stage: str, **more) -> dict:
    value = read(program)
    return _save(program, dict(value, move=dict(value["move"], stage=stage, **more)))


def switched(program: Path) -> dict:
    value = read(program)
    move = value["move"]
    # An old folder that was where the data is now is no old folder any more.
    value = _kept(value, Path(move["target"]), None)
    former = [*value["former"], {"data_root": move["data_root"], "moved_to": move["target"], "moved_at": now(),
                                 "copied": move.get("copied")}]
    return _save(program, dict(value, former=former, move=dict(move, stage=SWITCHED)))


def end(program: Path, **of_the_former) -> dict:
    """The move is over. of_the_former: more about the folder that was the data before, after a move that was made."""
    value = read(program)
    former = value["former"]
    if of_the_former:
        former = [*former[:-1], dict(former[-1], **of_the_former)]
    return _save(program, dict(value, former=former, move=None))


def keep_as(program: Path, folder: Path, name: Path | None) -> dict:
    """A folder that was the data before has this name now, or is gone. Agents may still name where the data was."""
    return _save(program, _kept(read(program), folder, name))


def _kept(value: dict, folder: Path, name: Path | None) -> dict:
    return dict(value, former=[dict(move, kept_as=name and str(name)) if move.get("kept_as") and Path(move["kept_as"]) == folder else move
                               for move in value["former"]])


def undone(program: Path) -> dict:
    """The data is where it was: the folder is no former one."""
    value = read(program)
    return _save(program, dict(value, former=value["former"][:-1], move=None))


def _save(program: Path, value: dict) -> dict:
    _again(lambda: write(program / FILE, value))
    return value


def code_of(error: Exception) -> str:
    """What the page is told of why a move did not go on."""
    return getattr(error, "code", None) or (str(error) if re.fullmatch("[A-Z0-9_]+", str(error)) else type(error).__name__)


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def below(path: Path | str, folder: Path | str) -> Path | None:
    """The part of a path below a folder, however the two are written; None if it is not below it."""
    whole, start = (Path(os.path.abspath(str(value).removeprefix(LONG))) for value in (path, folder))
    return whole.relative_to(start) if whole.is_relative_to(start) else None
