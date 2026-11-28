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
from memorive.platform.windows_paths import windows_io_path

TEMPORARY = ".moving"  # the ending of a file or folder that is still being copied


def final_name(temporary: Path) -> Path:
    return temporary.with_name(temporary.name.removesuffix(TEMPORARY).rsplit(".", 1)[0])


def sha256_of(file: Path) -> str:
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest().upper()


def _folders_in(folder: Path, onerror: Callable[[OSError], None] | None = None) -> Iterator[tuple[str, list[str]]]:
    """What a folder junction leads to belongs elsewhere (os.walk would go into it)."""
    for parent, folders, names in os.walk(folder, onerror=onerror):
        folders[:] = [name for name in folders if not os.path.isjunction(os.path.join(parent, name))]
        yield parent, names


def files_in(folder: Path) -> dict[str, Path]:
    """A missing or unlistable folder raises: two unlistable folders must not look equal."""
    def stop(error: OSError):
        raise error

    if not folder.is_dir():
        raise FileNotFoundError(folder)
    return {Path(parent, name).relative_to(folder).as_posix(): Path(parent, name)
            for parent, names in _folders_in(folder, stop) for name in names}


def copy_file(source: Path, target: Path, sha256: str | None = None, copied: Callable[[int], None] = lambda size: None) -> str:
    """To a place where there is none: the copy is read back and appears whole. sha256: what it must be.
    Returns the sha256.
    """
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
    """The whole folder appears at once. Returns each file's sha256 by its path."""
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
    """For the program's own folders; read-only files, originals among them, go too."""
    def again(function, name, _error):
        if function in (os.unlink, os.remove):
            remove_file(Path(name))
        else:
            try:
                function(name)
            except OSError:
                pass

    shutil.rmtree(folder, onexc=again)


def clear(folder: Path, equal_in: Iterable[Path], *, whole: bool = False) -> bool:
    """Removes only files that have an equal file in one of the other folders, then empty folders. whole:
    nothing unless every file has one. Open files, unmatched ones and junctions stay. Returns whether
    the folder is gone.
    """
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
    """A read-only file loses the name without losing read-only, so the other names of an original kept once
    stay read-only. False if another program has it open.
    """
    try:
        if _delete_ignoring_read_only(file):
            return True
        file.chmod(stat.S_IWRITE)
        file.unlink(missing_ok=True)
        return True
    except OSError:  # open in another program
        return False


def _delete_ignoring_read_only(file: Path) -> bool:
    """Windows 10 1809 and later: without clearing read-only first. False where that is not possible, and
    the caller then clears it.
    """
    if os.name != "nt":
        return False
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                     wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    kernel32.SetFileInformationByHandle.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    delete, share_all, open_existing, open_reparse_point = 0x00010000, 7, 3, 0x00200000
    handle = kernel32.CreateFileW(str(windows_io_path(file)), delete, share_all, None, open_existing,
                                  open_reparse_point, None)
    if handle == wintypes.HANDLE(-1).value:
        error = ctypes.get_last_error()
        if error in (2, 3):  # not there
            return True
        raise ctypes.WinError(error)  # open in another program, or no right to delete it
    try:
        flags = ctypes.c_ulong(0x1 | 0x10)  # FILE_DISPOSITION_FLAG_DELETE | ..._IGNORE_READONLY_ATTRIBUTE
        return bool(kernel32.SetFileInformationByHandle(handle, 21, ctypes.byref(flags), ctypes.sizeof(flags)))
    finally:  # FileDispositionInfoEx = 21; the name goes when the handle is closed
        kernel32.CloseHandle(handle)


# ── one original under several names ──
# The inbox, the working copy and each job's products keep a paper's original. On one NTFS drive these
# are hard links to one file; another drive gets a copy. The file is read-only, since saving through
# any name would change the original under all of them.

LINK_PREFIX = ".link-"  # the beginning of the name of a link that is not in place yet


def read_only(file: Path) -> None:
    os.chmod(file, stat.S_IREAD)


def keep_one(source: Path, target: Path) -> str:
    """A hard link where possible, else a copy (another drive, no links, too many names). An existing target
    is replaced unless it is that file. Returns "linked" or "copied".
    """
    if target.is_file() and os.path.samefile(source, target):
        read_only(target)
        return "linked"
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f"{LINK_PREFIX}{uuid.uuid4().hex[:8]}{TEMPORARY}")
    try:
        os.link(source, temporary)
        how = "linked"
    except OSError:
        copy_file(source, temporary)
        how = "copied"
    try:
        read_only(temporary)
        if target.exists() and not remove_file(target):
            raise PermissionError(f"STORAGE_ORIGINAL_IN_USE:{target.name}")
        temporary.rename(target)
    except BaseException:
        remove_file(temporary)
        raise
    return how


def replace_with_link(kept: Path, other: Path) -> int:
    """other equals kept on the same drive. Returns the bytes freed, none while other's file has another
    name. On OSError, other stays as it was.
    """
    if os.path.samefile(kept, other):
        return 0
    facts = os.stat(other)
    if facts.st_size != os.stat(kept).st_size or sha256_of(other) != sha256_of(kept):
        raise StorageError("STORAGE_ORIGINALS_DIFFER")
    temporary = other.with_name(f"{LINK_PREFIX}{uuid.uuid4().hex[:8]}{TEMPORARY}")
    os.link(kept, temporary)
    try:
        read_only(temporary)
        os.chmod(other, stat.S_IWRITE)  # os.replace does not write over a read-only file
        os.replace(temporary, other)
    except BaseException:
        remove_file(temporary)
        if other.is_file() and not os.path.samefile(kept, other):
            read_only(other)
        raise
    return facts.st_size if facts.st_nlink <= 1 else 0
