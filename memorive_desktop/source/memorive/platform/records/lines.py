"""Line records (DATA_FILES.md, "Line records"): one JSON object per line, UTF-8, LF, keys sorted, appended.

The later line with an id is the record as it is now; earlier lines stay. An append writes one whole line
and flushes it to disk. A last line without its line end was cut off by a crash: read_lines skips and
reports it and the next append cuts it away first. erase is the one rewrite, for text the user had
forgotten or erased. Only memo's service writes these files, so a lock per file within the process is enough.

Inside undo_on_error every write of this package (append, write_atomic, erase, remove_file, and move_to_history in
notes.py) notes what the file was before; an error inside puts all of them back, the latest first. Store.tx
writes a transaction's files and commits inside it, so a write that fails halfway leaves no file of it behind.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import threading
from typing import Any, Iterable, Mapping
import uuid

from memorive.platform.records.ids import STORED_ID
from memorive.platform.windows_paths import windows_io_path

_LOCKS: dict[str, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()
_MONTH = re.compile(r"\d{4}-\d{2}")
_JOURNAL: ContextVar[list | None] = ContextVar("records_journal", default=None)
SCHEMA = 1  # the highest record format this version writes; a line with a higher one was written by a later version
_NEWER: dict[str, set[str]] = {}  # line file -> ids a later version wrote lines for, as read_lines last found them


class _Undo:
    undone = False  # set once every file was put back after an error
    failed: tuple = ()  # the errors of the files that could not be put back


@contextmanager
def undo_on_error():
    """Put back every file this package changed inside the block if the block raises. The object it gives says
    afterwards whether that went through (undone)."""
    journal: list = []
    state = _Undo()
    token = _JOURNAL.set(journal)
    try:
        yield state
    except BaseException:
        # Each file is put back on its own: one that cannot be (held by another program) does not keep the others
        # as the block left them. undone stays False then, and the caller keeps what lets a start finish the job.
        failed = []
        for undo in reversed(journal):
            try:
                undo()
            except Exception as exc:
                failed.append(exc)
        state.failed = tuple(failed)
        state.undone = not failed
        raise
    finally:
        _JOURNAL.reset(token)


def note_undo(undo) -> None:
    """Remember how to put a change back, when inside undo_on_error."""
    journal = _JOURNAL.get()
    if journal is not None:
        journal.append(undo)


def _restore_bytes(target: Path, before: bytes | None):
    def undo():
        if before is None:
            if target.exists():
                target.unlink()
        elif not (target.exists() and target.read_bytes() == before):  # a change that failed left the file as it was
            write_atomic(target, before, journal=False)
    return undo


@dataclass
class Lines:
    records: list[dict[str, Any]] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)  # LINE_CUT_OFF:<line> and LINE_INVALID:<line>


def _key(path: Path | str) -> str:
    return os.path.normcase(str(Path(path).resolve(strict=False)))


def _lock(path: Path) -> threading.Lock:
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(_key(path), threading.Lock())


def newer(record: Mapping[str, Any]) -> bool:
    """Whether a later version wrote this record (its schema is above this version's)."""
    schema = record.get("schema")
    return isinstance(schema, int) and not isinstance(schema, bool) and schema > SCHEMA


def encode_line(record: Mapping[str, Any]) -> bytes:
    if not isinstance(record, Mapping):
        raise ValueError("RECORD_LINE_NOT_OBJECT")
    if not isinstance(record.get("id"), str) or STORED_ID.fullmatch(record["id"]) is None:
        raise ValueError("RECORD_LINE_ID_INVALID")
    if not isinstance(record.get("kind"), str) or not record["kind"]:
        raise ValueError("RECORD_LINE_KIND_INVALID")
    text = json.dumps(dict(record), ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return text.encode("utf-8") + b"\n"


def read_lines(path: Path | str) -> Lines:
    """The records of a line file in order; a missing file has none."""
    target = windows_io_path(Path(path))
    if not target.is_file():
        return Lines()
    data = target.read_bytes()
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    result = Lines()
    later: set[str] = set()
    pieces = data.split(b"\n")
    for number, piece in enumerate(pieces, start=1):
        if number == len(pieces):
            if piece.strip():
                result.problems.append(f"LINE_CUT_OFF:{number}")
            break
        if not piece.strip():
            continue
        try:
            value = json.loads(piece.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            value = None
        if not isinstance(value, dict) or not isinstance(value.get("id"), str):
            result.problems.append(f"LINE_INVALID:{number}")
            continue
        if newer(value):
            # Read as it is; its id gets no line from this version (append refuses), which would be read as the
            # older format and lose what the later version keeps.
            result.problems.append(f"SCHEMA_NEWER:{number}:{value['id']}")
            later.add(value["id"])
        result.records.append(value)
    if later:
        _NEWER[_key(path)] = later
    else:
        _NEWER.pop(_key(path), None)
    return result


def _newer_ids(path: Path | str) -> set[str]:
    """The ids a later version wrote lines for in this file, and, for a file of one month (2026-11.jsonl), in the
    other months' files of the same folder: a record split by month must not get a line of this version in one
    month after a later version's line in another."""
    key = _key(path)
    found = set(_NEWER.get(key, ()))
    if _MONTH.fullmatch(Path(path).stem):
        folder = os.path.dirname(key)
        for other, ids in list(_NEWER.items()):
            if os.path.dirname(other) == folder and _MONTH.fullmatch(Path(other).stem):
                found |= ids
    return found


def append(path: Path | str, record: Mapping[str, Any]) -> None:
    """Append one record as one line, flushed to disk; the folder is made when missing."""
    line = encode_line(record)
    if record["id"] in _newer_ids(path):
        raise ValueError("RECORD_SCHEMA_NEWER")
    target = windows_io_path(Path(path))
    with _lock(Path(path)):
        target.parent.mkdir(parents=True, exist_ok=True)
        existed = target.exists()
        with target.open("a+b") as stream:
            size = stream.seek(0, os.SEEK_END)
            if existed:
                note_undo(_restore_bytes(target, target.read_bytes()))
            else:
                note_undo(_restore_bytes(target, None))
            if size:
                stream.seek(size - 1)
                if stream.read(1) != b"\n":
                    # A cut-off last line was never acknowledged; cut it away so the new line stands alone.
                    stream.seek(0)
                    keep = stream.read().rfind(b"\n") + 1
                    stream.truncate(keep)
                    stream.seek(keep)
            stream.write(line)
            stream.flush()
            os.fsync(stream.fileno())


def current(records: Iterable[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """Each id with its last line: the records as they are now, in the order they first appeared."""
    latest: dict[str, dict[str, Any]] = {}
    for record in records:
        latest[record["id"]] = dict(record)
    return latest


def write_atomic(path: Path, data: bytes, *, journal: bool = True) -> None:
    """Write a whole file: a temporary file in the same folder, flushed, then moved over the old one."""
    target = windows_io_path(Path(path))
    target.parent.mkdir(parents=True, exist_ok=True)
    if journal:
        note_undo(_restore_bytes(target, target.read_bytes() if target.exists() else None))
    temporary = target.parent / f".{uuid.uuid4().hex}.tmp"
    try:
        with temporary.open("xb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
    finally:
        if temporary.exists():
            temporary.unlink()


def erase(path: Path | str, identity: str, fields: Iterable[str], *, then: Mapping[str, Any] | None = None) -> int:
    """Empty the given text fields of every line of one record, rewriting the file whole; returns how many
    lines changed. then: the line that marks the record erased, added in the same rewrite, so that a stop
    leaves the file with the text or with the erasure, never with neither. The caller notes it in
    ledger/redactions.jsonl (id, time, reason, never the text)."""
    names = tuple(fields)
    with _lock(Path(path)):
        lines = read_lines(path)
        # A cut-off last line was never a record; the rewrite drops it, as the next append would.
        damaged = [problem for problem in lines.problems if not problem.startswith("LINE_CUT_OFF:")]
        if damaged:
            raise ValueError("RECORD_LINES_DAMAGED:" + ",".join(damaged))
        changed = 0
        for record in lines.records:
            if record["id"] == identity and any(record.get(name) for name in names):
                for name in names:
                    if name in record:
                        record[name] = ""
                changed += 1
        if then is not None:
            lines.records.append(dict(then))
        if changed or then is not None or len(lines.problems) > len(damaged):
            write_atomic(Path(path), b"".join(encode_line(record) for record in lines.records))
        return changed


def remove_file(path: Path | str) -> None:
    """Delete a file of a record (a deleted record); put back inside undo_on_error if the write fails."""
    target = windows_io_path(Path(path))
    if target.exists():
        note_undo(_restore_bytes(target, target.read_bytes()))
        target.unlink()


def month_file(folder: Path | str, at: str) -> Path:
    """The file of the month of at (ISO 8601): <folder>/2026-11.jsonl."""
    month = at[:7] if isinstance(at, str) else ""
    if _MONTH.fullmatch(month) is None:
        raise ValueError("RECORD_TIME_INVALID")
    return Path(folder) / f"{month}.jsonl"
