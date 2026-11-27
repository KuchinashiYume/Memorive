"""The copy of the data folder: every file the same at the new place before anything refers to it.

Nothing else has the data open meanwhile: the move holds its lock. The old folder is only read.
"""
from __future__ import annotations

import os
from pathlib import Path
import stat
from typing import Callable, NamedTuple

from memorive.documents.storage.files import copy_file, sha256_of
from memorive.platform.windows_paths import windows_io_path

# Temporary files, the lock that the move itself holds, and what is written again at every start.
LEFT_OUT = frozenset({"temp", ".memorive-update.lock", "installer-directory-roles.json"})


class DataMoveError(RuntimeError):
    """What stands in the way of a move; the code says why, also to the window."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(code)
        self.code = code
        self.detail = detail


class Tree(NamedTuple):
    files: dict[str, tuple[int, int]]  # by the path in the folder: the size and the time of the last change
    folders: list[str]
    same: dict[str, str] = {}  # a file that is another name of an earlier one (an original kept once): that one

    @property
    def bytes(self) -> int:
        """The space the files take: a file with several names once."""
        return sum(facts[0] for name, facts in self.files.items() if name not in self.same)


# A file this large may be one of the names of a paper's original (documents/storage/files.keep_one); smaller ones are
# not asked which file they are, which would cost a call each, and are copied as they are.
_NAMES_LOOKED_AT_FROM = 64 * 1024


def tree(folder: Path) -> Tree:
    """What is in the data folder and belongs to it. A folder that is missing, cannot be listed or has a link in it is
    an error: what a link leads to is not part of the data."""
    root = windows_io_path(folder)
    found = Tree({}, [], {})
    first: dict[int, str] = {}  # file index: the first name it has

    def look(below: Path, prefix: str) -> None:
        with os.scandir(below) as entries:
            for entry in sorted(entries, key=lambda entry: entry.name):
                if not prefix and entry.name.casefold() in LEFT_OUT:
                    continue
                name = prefix + entry.name
                facts = entry.stat(follow_symlinks=False)
                if entry.is_symlink() or facts.st_file_attributes & 0x400:
                    raise DataMoveError("DATA_MOVE_LINK_IN_DATA", name)
                if entry.is_dir(follow_symlinks=False):
                    found.folders.append(name)
                    look(Path(entry.path), name + "/")
                else:
                    found.files[name] = (facts.st_size, facts.st_mtime_ns)
                    if facts.st_size >= _NAMES_LOOKED_AT_FROM:
                        earlier = first.setdefault(entry.inode(), name)
                        if earlier != name:
                            found.same[name] = earlier

    look(root, "")
    return found


def copy_data(source: Path, target: Path, copied: Callable[[int], None]) -> dict[str, tuple[int, int]]:
    """Copy the data to a folder of the move's own, in which an earlier attempt may have left files. copied is told how
    many bytes are done and may stop the copy by raising. Returns what was copied, as tree() tells of the files."""
    source, target = windows_io_path(source), windows_io_path(target)
    target.mkdir(parents=True, exist_ok=True)
    done: dict[str, tuple[int, int]] = {}
    for _attempt in range(3):  # a file that changes meanwhile is copied again
        now = tree(source)
        for name in now.folders:
            (target / name).mkdir(parents=True, exist_ok=True)
        fresh = [name for name, facts in now.files.items() if done.get(name) != facts]
        if not fresh and done.keys() == now.files.keys():
            break
        for name in fresh:
            if name in now.same and _link(target / now.same[name], target / name):
                continue
            _copy(source / name, target / name, copied, again=name in done)
        done = now.files
    else:
        raise DataMoveError("DATA_MOVE_SOURCE_CHANGED")
    for name in tree(target).files.keys() - done.keys():  # left by an earlier attempt, or gone from the data since
        (target / name).chmod(stat.S_IWRITE)
        (target / name).unlink()
    return done


def _link(earlier: Path, target: Path) -> bool:
    """Give the copy of an earlier name this name too, as the data has it. False: it is copied instead."""
    if target.exists():
        if earlier.is_file() and os.path.samefile(earlier, target):
            return True
        target.chmod(stat.S_IWRITE)
        target.unlink()
    try:
        os.link(earlier, target)
        return True
    except OSError:  # the earlier one is not there, or the drive has no links
        return False


def _copy(source: Path, target: Path, copied: Callable[[int], None], *, again: bool) -> None:
    if target.exists():
        if not again and target.stat().st_size == source.stat().st_size and sha256_of(target) == sha256_of(source):
            copied(source.stat().st_size)  # by an earlier attempt
            return
        target.chmod(stat.S_IWRITE)  # an original is read-only
        target.unlink()
    copy_file(source, target, copied=(lambda size: None) if again else copied)
