"""The records that say where the data of an installation is, and changing them all.

A start needs them to agree (product_identity.installed_environment, update_startup), and they are several files. Each
is written whole, and what is at its new place already stays as it is, so they can be gone over again: a start that
finds the move at SWITCHING or UNDOING does that, whatever the interruption left.

The records of a portable copy name its own folder too, and are changed the same way when it was moved.
"""
from __future__ import annotations

from datetime import date
from itertools import count
import json
from pathlib import Path
from typing import Any, Iterable, NamedTuple

from active_place import desktop_folder, portable_folder, webview_folder
from data_move import record
from update_maintenance import write
from update_startup import lock_file


class _Change(NamedTuple):
    moved: list[tuple[Path, Path]]  # what was at the first place is at the second
    data: Path  # where the data is from now on
    webviews: Path | None = None  # where the browser folders are; None: where they were

    def of(self, value: Any) -> Any:
        """A record's value with every path as it is now."""
        if isinstance(value, dict):
            changed = {key: self.of(item) for key, item in value.items()}
            if value.get("webview_root"):
                changed["webview_root"] = str(webview_folder(self.webviews or Path(value["webview_root"]).parent, self.data))
            return changed
        if isinstance(value, list):
            return [self.of(item) for item in value]
        return self.path(value) if isinstance(value, str) and Path(value).is_absolute() else value

    def path(self, value: str) -> str:
        for old, new in self.moved:
            if record.below(value, new) is not None:
                return value
            inside = record.below(value, old)
            if inside is not None:
                return str(new / inside)
        return value

    def make(self, records: Iterable[Path]) -> None:
        for file in records:
            if file.is_file():
                value = json.loads(file.read_text(encoding="utf-8-sig"))
                changed = self.of(value)
                if changed != value:
                    write(file, changed)


def _of_data(data: Path) -> list[Path]:
    """The owner's last: as long as it names the old place, an unfinished copy is known by it (check.unfinished_copy)."""
    return [data / "installer-default-language.json", desktop_folder(data / "localappdata") / "state" / "private-profile-selection.json",
            data / "data-owner.json"]


def _of_program(program: Path) -> list[Path]:
    """In the order they are written. The update helper reads its earlier updates too, and they have to name the data
    it works with (UpdateEngine.Read)."""
    updates = program / "updates"
    return [*sorted((program / "versions").glob("*/version-state.json")), *sorted(updates.glob("*/transaction.json")),
            updates / "active-profile.json", program / "current.json", updates / "binding.json"]


def switch(program: Path) -> None:
    """The data is at its new place from now on. If that cannot be recorded, it stays at the old one."""
    move = record.advance(program, record.SWITCHING)["move"]
    try:
        _finish_switch(program, move)
    except (OSError, RuntimeError, ValueError) as error:
        _stay(program, move, error)
        raise


def _finish_switch(program: Path, move: dict) -> None:
    old, new = Path(move["data_root"]), Path(move["target"])
    if not (new / "data-owner.json").is_file():
        raise RuntimeError("DATA_MOVE_PLACE_NOT_THERE")  # its drive is not connected, for example
    _between(old, new).make([*_of_data(new), *_of_program(program)])
    record.switched(program)


def _stay(program: Path, move: dict, error: Exception) -> None:
    """The records name the old place again: nothing has opened the new one yet. The move can go on later."""
    old, new = Path(move["data_root"]), Path(move["target"])
    _between(new, old).make([*_of_data(new), *_of_program(program)])
    record.advance(program, record.COPIED, error=record.code_of(error))


def _between(old: Path, new: Path) -> _Change:
    """A record may name the folder a drive letter or a short name stands for, where another says the letter or name."""
    return _Change([(old, new), (old.resolve(), new)], new)


def finish_interrupted(program: Path) -> None:
    """Called at every start, before the program looks where its data is."""
    if _interrupted(program) is None:
        return
    release = lock_file(program / "data-move.lock", share=False)
    try:
        move = _interrupted(program)
        if move is not None and move["stage"] == record.UNDOING:
            _finish_undo(program, move)
        elif move is not None:
            try:
                _finish_switch(program, move)
            except (OSError, RuntimeError, ValueError) as error:
                _stay(program, move, error)  # the program opens where the data was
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
    _finish_undo(program, record.advance(program, record.UNDOING)["move"])


def _finish_undo(program: Path, move: dict) -> None:
    """The records in the program folder; those in the copy of the data are not used again."""
    _between(Path(move["target"]), Path(move["data_root"])).make(_of_program(program))
    record.undone(program)


def follow_moved_copy(program: Path, webviews: Path | None = None) -> None:
    """A portable copy whose records are in this folder: if it came from elsewhere together with them, they name the
    place it came from, and from now on this one. The binding is written last, it says which place that was.

    webviews: where this user has the browser folders; an updated copy may come from another computer."""
    updates = program / "updates"
    if (updates / "activation-gate.json").exists():
        raise RuntimeError("UPDATE_RECOVERY_REQUIRED")
    binding = json.loads((updates / "binding.json").read_text(encoding="utf-8-sig"))
    folder = portable_folder(program)
    moved = [(Path(binding["program_root"]), program), (Path(binding["legacy_entry"]).parent, folder)]
    data = Path(_Change(moved, folder).path(binding["data_root"]))
    _Change(moved, data, webviews).make([program / "install-owner.json", program / "memorive-launch.json",
                                         folder / "memorive-launch.json", *_of_data(data), *_of_program(program)])


def confirm(program: Path) -> bool:
    """The program is open: if its data was moved, the move is over, and the old folder gets another name, so that
    nothing takes it for the data. If a file in it is open, it keeps its name for now, and this returns False."""
    move = record.move_under_way(program)
    if move is not None and move["stage"] == record.SWITCHED:
        record.end(program, kept_as=move["data_root"])
    return all([_rename(program, Path(former["data_root"])) for former in record.read(program)["former"]
                if former.get("kept_as") == former["data_root"]])


def _rename(program: Path, old: Path) -> bool:
    name = f"{old.name}.moved-{date.today():%Y%m%d}"
    kept = next(folder for number in count(1)
                if not (folder := old.with_name(name if number == 1 else f"{name}-{number}")).exists())
    try:
        old.rename(kept)
    except FileNotFoundError:
        kept = None
    except OSError:
        return False
    record.keep_as(program, old, kept)
    return True
