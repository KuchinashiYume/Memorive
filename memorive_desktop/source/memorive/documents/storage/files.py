"""Copying and clearing folders so that no file is lost: what is removed has an equal file elsewhere."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import shutil
import stat
import time
from typing import Callable, Iterable, Iterator
import uuid

from memorive.platform.folders import StorageError

TEMPORARY = ".moving"  # the ending of a file or folder that is still being copied


def final_name(temporary: Path) -> Path:
    """The file or folder that a temporary one is to become."""
    return temporary.with_name(temporary.name.removesuffix(TEMPORARY).rsplit(".", 1)[0])


def sha256_of(file: Path) -> str:
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest().upper()


def _folders_in(folder: Path, onerror: Callable[[OSError], None] | None = None) -> Iterator[tuple[str, list[str]]]:
    """The folder and those below it, each with the names of its files. What a folder junction in it leads to belongs
    elsewhere (os.walk goes into one)."""
    for parent, folders, names in os.walk(folder, onerror=onerror):
        folders[:] = [name for name in folders if not os.path.isjunction(os.path.join(parent, name))]
        yield parent, names


def files_in(folder: Path) -> dict[str, Path]:
    """The files below a folder by their path in it. A folder that is missing or cannot be listed is an error: two
    folders that cannot be listed must not seem equal."""
    def stop(error: OSError):
        raise error

    if not folder.is_dir():
        raise FileNotFoundError(folder)
    return {Path(parent, name).relative_to(folder).as_posix(): Path(parent, name)
            for parent, names in _folders_in(folder, stop) for name in names}


def copy_file(source: Path, target: Path, sha256: str | None = None, copied: Callable[[int], None] = lambda size: None) -> str:
    """Copy a file to a place where there is none, read the copy again, and let it appear whole. sha256: what the file
    must be. Returns the sha256."""
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f"{target.name}.{uuid.uuid4().hex[:8]}{TEMPORARY}")
    digest = hashlib.sha256()
    try:
        with source.open("rb") as reader, temporary.open("xb") as writer:
            for block in iter(lambda: reader.read(1024 * 1024), b""):
                digest.update(block)
                writer.write(block)
                copied(len(block))
            writer.flush()
            os.fsync(writer.fileno())
        shutil.copystat(source, temporary)
        found = digest.hexdigest().upper()
        if sha256_of(temporary) != found or (sha256 is not None and found != sha256):
            raise StorageError("STORAGE_COPY_DIFFERS")
        temporary.rename(target)  # refused if something is there
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    return found


def copy_folder(source: Path, target: Path, copied: Callable[[int], None]) -> dict[str, str]:
    """Copy a folder to a place where there is nothing, so that the whole of it appears at once. Returns the sha256
    of each file by its path."""
    temporary = target.with_name(f"{target.name}.{uuid.uuid4().hex[:8]}{TEMPORARY}")
    temporary.mkdir(parents=True)
    try:
        hashes = {name: copy_file(file, temporary / name, copied=copied) for name, file in files_in(source).items()}
        if set(files_in(source)) != set(files_in(temporary)) or set(hashes) != set(files_in(temporary)):
            raise StorageError("STORAGE_COPY_DIFFERS")
        for attempt in range(20):
            try:
                temporary.rename(target)
                break
            except PermissionError:  # the files are new: a virus scanner has one of them open
                if attempt == 19:
                    raise
                time.sleep(.25)
    except BaseException:
        remove_folder(temporary)
        raise
    return hashes


def remove_folder(folder: Path) -> None:
    """Remove a folder of the program's own that is not needed; what cannot be removed stays."""
    shutil.rmtree(folder, ignore_errors=True)


def clear(folder: Path, equal_in: Iterable[Path], *, whole: bool = False) -> bool:
    """Remove the files of a folder that have an equal file, by the path in it, in one of the other folders, and the
    folders that are empty then. whole: nothing is removed unless every file has one. Returns whether the folder is
    gone; a file that is open, or has no equal one, stays, and so does a folder junction."""
    if not folder.is_dir():
        return True
    others = list(equal_in)
    spare = {name: file for name, file in files_in(folder).items()
             if any((other / name).is_file() and sha256_of(other / name) == sha256_of(file) for other in others)}
    if whole and len(spare) != len(files_in(folder)):
        return False
    for file in spare.values():
        remove_file(file)
    for parent in reversed([parent for parent, _names in _folders_in(folder)]):  # those below first
        try:
            os.rmdir(parent)
        except OSError:  # not empty
            pass
    return not folder.exists()


def remove_file(file: Path) -> bool:
    try:
        file.chmod(stat.S_IWRITE)
        file.unlink(missing_ok=True)
        return True
    except OSError:  # open in another program
        return False
