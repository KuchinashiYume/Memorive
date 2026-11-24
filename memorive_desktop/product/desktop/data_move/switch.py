"""The records of an installation that say where its data is, and changing them all.

A start needs them to agree (product_identity.installed_environment, update_startup), and they are several files: the
new contents and the old ones are in the record of the move before the first is written, current.json is written last,
and a start that finds the move at SWITCHING or UNDOING writes them again.
"""
from __future__ import annotations

from datetime import date
import hashlib
from itertools import count
import json
from pathlib import Path
from typing import Any

from active_place import desktop_folder
from data_move import record
from update_maintenance import write
from update_startup import lock_file


def webview_folder(former: str, data: Path) -> str:
    """The browser folder of a data folder, beside the former one: Engine.WebViewPath (installer/windows) and
    installed_environment name it after the data folder's path. Nothing is kept in it."""
    return str(Path(former).parent / hashlib.sha256(str(data).upper().encode("utf-8")).hexdigest()[:16].upper())


def _moved(value: Any, old: Path, new: Path) -> Any:
    """A record's value with every path in the old data folder at the same place in the new one."""
    if isinstance(value, dict):
        changed = {key: _moved(item, old, new) for key, item in value.items()}
        if "webview_root" in value and value.get("data_root") and changed["data_root"] != value["data_root"]:
            changed["webview_root"] = webview_folder(value["webview_root"], new)
        return changed
    if isinstance(value, list):
        return [_moved(item, old, new) for item in value]
    if isinstance(value, str) and Path(value).is_absolute():
        inside = record.below(value, old)
        return value if inside is None else str(new / inside)
    return value


def _records(program: Path, new: Path) -> list[Path]:
    """In the order they are written."""
    state = desktop_folder(new / "localappdata") / "state"
    updates = program / "updates"
    return [new / "data-owner.json", new / "installer-default-language.json", state / "private-profile-selection.json",
            *sorted((program / "versions").glob("*/version-state.json")),
            updates / "binding.json", updates / "active-profile.json", program / "current.json"]


def _contents(program: Path, old: Path, new: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """What the records say and what they are to say, by their path; only those that name the old data."""
    before, after = {}, {}
    for path in _records(program, new):
        if path.is_file():
            value = json.loads(path.read_text(encoding="utf-8-sig"))
            changed = _moved(value, old, new)
            if changed != value:
                before[str(path)], after[str(path)] = value, changed
    return before, after


def switch(program: Path) -> None:
    """The data is at its new place from now on."""
    move = record.move_under_way(program)
    before, after = _contents(program, Path(move["data_root"]), Path(move["target"]))
    record.advance(program, record.SWITCHING, before=before, after=after)
    _write(after)
    record.switched(program)


def _write(contents: dict[str, Any]) -> None:
    for path, value in contents.items():
        write(Path(path), value)


def finish_interrupted(program: Path) -> None:
    """Called at every start, before the program looks where its data is."""
    if _interrupted(program) is None:
        return
    release = lock_file(program / "data-move.lock", share=False)
    try:
        move = _interrupted(program)
        if move is not None and move["stage"] == record.SWITCHING:
            _write(move["after"])
            record.switched(program)
        elif move is not None:
            _write_back(program, move)
    finally:
        release()


def _interrupted(program: Path) -> dict | None:
    move = record.move_under_way(program)
    return move if move is not None and move["stage"] in (record.SWITCHING, record.UNDOING) else None


def undo(program: Path) -> None:
    """Back to the old place, which is as it was when the move began; only before the program was seen at the new one."""
    move = record.move_under_way(program)
    if move is None or move["stage"] != record.SWITCHED:
        raise ValueError("DATA_MOVE_NOT_UNDOABLE")
    record.advance(program, record.UNDOING)
    _write_back(program, move)


def _write_back(program: Path, move: dict) -> None:
    """The records in the program folder; those in the copy of the data are not used again."""
    _write({path: value for path, value in move["before"].items() if record.below(path, program) is not None})
    record.undone(program)


def confirm(program: Path) -> None:
    """The program is open with the data at its new place: the old folder gets another name, so that nothing takes it
    for the data. If a file in it is open, it keeps its name until the next start."""
    move = record.move_under_way(program)
    if move is None or move["stage"] != record.SWITCHED:
        return
    old = Path(move["data_root"])
    name = f"{old.name}.moved-{date.today():%Y%m%d}"
    kept = next(folder for number in count(1)
                if not (folder := old.with_name(name if number == 1 else f"{name}-{number}")).exists())
    try:
        old.rename(kept)
    except FileNotFoundError:
        record.end(program, kept_as=None)
        return
    except OSError:
        return
    record.end(program, kept_as=str(kept))
