"""Whether a folder the user chose can take the data, and what stands in the way of a move."""
from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
import shutil
from typing import Iterable, NamedTuple
import uuid

from data_move import record
from data_move.copying import DataMoveError, tree

FOLDER = "Memorive-Data"  # made in a folder the user chose that is not empty
SPARE_BYTES = 1024 ** 3  # left free at the new place: the program goes on writing there
FILE_SYSTEMS = ("NTFS", "ReFS")  # a new card is published with a hard link (card_distillation/segmented_distill/publish.py)
_FIXED_DRIVE = 3
_NATIVE = (".sqlite3", ".sqlite", ".db", ".bin")


class Refusal(NamedTuple):
    code: str
    detail: str = ""


class Check(NamedTuple):
    target: Path
    bytes: int
    free: int
    refusals: list[Refusal]


def target_in(chosen: Path) -> Path:
    """Where the data goes when the user chooses this folder: itself if it is empty or new. Setup and the update helper
    take no data folder of fewer than eight characters (Engine.RootPath)."""
    empty = not chosen.exists() or chosen.is_dir() and not any(chosen.iterdir())
    return chosen if empty and chosen != chosen.parent and len(str(chosen)) >= 8 else chosen / FOLDER


def incoming(target: Path) -> Path:
    """The folder the data is copied to; it becomes the target when the copy is whole."""
    return target.with_name(target.name + ".incoming")


def unfinished_copy(program: Path, target: Path) -> Path | None:
    """What an interrupted move copied for this target, which has its name already if all was copied."""
    move = record.move_under_way(program)
    if move is None or Path(move["target"]) != target:
        return None
    if incoming(target).is_dir():
        return incoming(target)
    try:
        owner = json.loads((target / "data-owner.json").read_text(encoding="utf-8-sig"))
        return target if record.below(owner["data_root"], move["data_root"]) == Path() else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def check(program: Path, data: Path, chosen: Path, keep_out: Iterable[Path] = ()) -> Check:
    """keep_out: the other storage locations."""
    if not chosen.is_absolute() or not Path(chosen.anchor).exists() or chosen.exists() and not chosen.is_dir():
        return Check(chosen, 0, 0, [Refusal("DATA_MOVE_FOLDER_NOT_FOUND")])
    chosen = Path(os.path.abspath(chosen))
    copy = unfinished_copy(program, chosen)
    target = chosen if copy is not None else target_in(chosen)
    copy = copy or unfinished_copy(program, target)
    refusals = [refusal for refusal in (
        _place(target), _overlap(target, [data, program, *keep_out]), _in_former(program, target), _occupied(target, copy),
        _updating(program)) if refusal]
    try:
        here = tree(data)
    except DataMoveError as error:
        return Check(target, 0, 0, [*refusals, Refusal(error.code, error.detail)])
    size = sum(facts[0] for facts in here.files.values())
    free = shutil.disk_usage(target.anchor).free
    there = sum(facts[0] for facts in tree(copy).files.values()) if copy else 0
    if free < size - min(there, size) + SPARE_BYTES:
        refusals.append(Refusal("DATA_MOVE_NO_SPACE"))
    long = _too_long(data, target, here.files)
    if long:
        refusals.append(Refusal("DATA_MOVE_PATH_TOO_LONG", long))
    return Check(target, size, free, refusals)


def _place(target: Path) -> Refusal | None:
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    root = target.anchor
    if root.startswith(chr(92) * 2) or kernel.GetDriveTypeW(ctypes.c_wchar_p(root)) != _FIXED_DRIVE:
        return Refusal("DATA_MOVE_DRIVE_NOT_FIXED")
    name = ctypes.create_unicode_buffer(64)
    if not kernel.GetVolumeInformationW(ctypes.c_wchar_p(root), None, 0, None, None, None, name, len(name)) or name.value not in FILE_SYSTEMS:
        return Refusal("DATA_MOVE_FILE_SYSTEM", name.value)
    there = next(folder for folder in (target, *target.parents) if folder.exists())
    for folder in (there, *there.parents):
        if folder.is_symlink() or folder.lstat().st_file_attributes & 0x400:
            return Refusal("DATA_MOVE_FOLDER_IS_A_LINK", str(folder))
    probe = there / f".memorive-{uuid.uuid4().hex[:8]}"
    try:
        probe.mkdir()
        probe.rmdir()
    except OSError:
        return Refusal("DATA_MOVE_FOLDER_NOT_WRITABLE")
    return None


def _overlap(target: Path, others: list[Path]) -> Refusal | None:
    for other in others:
        if record.below(target, other) is not None or record.below(other, target) is not None:
            return Refusal("DATA_MOVE_FOLDER_IN_USE", str(other))
    return None


def _in_former(program: Path, target: Path) -> Refusal | None:
    """A folder in one that was the data before: that one is deleted some day."""
    for move in record.read(program)["former"]:
        if move.get("kept_as") and record.below(target, move["kept_as"]) not in (None, Path()):
            return Refusal("DATA_MOVE_FOLDER_IN_USE", move["kept_as"])
    return None


def _occupied(target: Path, copy: Path | None) -> Refusal | None:
    for folder in (target, incoming(target)):
        if folder != copy and folder.exists() and any(folder.iterdir()):
            return Refusal("DATA_MOVE_TARGET_NOT_EMPTY", str(folder))
    return None


def _updating(program: Path) -> Refusal | None:
    """An update that is being made or has to be recovered. One that was only downloaded names no data yet."""
    updates = program / "updates"
    if (updates / "activation-gate.json").exists():
        return Refusal("DATA_MOVE_UPDATE_UNFINISHED")
    for file in updates.glob("*/transaction.json"):
        plan = json.loads(file.read_text(encoding="utf-8-sig"))
        if plan.get("new_version") and plan.get("stage") not in ("COMPLETE", "FAILED", "CANCELLED", "ROLLED_BACK"):
            return Refusal("DATA_MOVE_UPDATE_UNFINISHED", file.parent.name)
    return None


def _too_long(data: Path, target: Path, files: Iterable[str]) -> str | None:
    """A database or a vector index that could not be opened at the new place: SQLite and Chroma take no long form of
    a path. The program opens its other files with it (memorive/platform/windows_paths.py)."""
    limit = 259 - len("-journal")
    before, after = len(str(data)) + 1, len(str(target)) + 1
    return next((name for name in files if name.endswith(_NATIVE) and before + len(name) <= limit < after + len(name)), None)
