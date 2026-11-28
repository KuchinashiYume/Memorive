"""File records (DATA_FILES.md, "File records"): a header between two lines of ---, each line <key>: <one-line
JSON value>, then a Markdown body. One-line JSON is also YAML, so Obsidian shows the header as properties.
A file is written whole (temporary file, flushed, moved over); a replaced version moves to history/ unchanged.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
from typing import Any, Mapping

from memorive.platform.records.ids import STORED_ID
from memorive.platform.records.lines import note_undo, write_atomic
from memorive.platform.windows_paths import windows_io_path

_KEY = re.compile(r"[a-z0-9_]{1,64}")
FENCE = "---"


@dataclass
class Note:
    header: dict[str, Any]
    body: str


def encode_note(header: Mapping[str, Any], body: str) -> bytes:
    if not isinstance(header.get("id"), str) or STORED_ID.fullmatch(header["id"]) is None:
        raise ValueError("RECORD_FILE_ID_INVALID")
    lines = [FENCE]
    for key, value in header.items():
        if not isinstance(key, str) or _KEY.fullmatch(key) is None:
            raise ValueError("RECORD_FILE_KEY_INVALID")
        lines.append(f"{key}: {json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)}")
    lines.append(FENCE)
    text = body.replace("\r\n", "\n").replace("\r", "\n")
    if text and not text.endswith("\n"):
        text += "\n"
    return ("\n".join(lines) + "\n" + text).encode("utf-8")


_NEWER_NOTES: set[str] = set()  # note files a later version wrote, as read_note last found them


def read_note(path: Path | str) -> Note:
    text = windows_io_path(Path(path)).read_bytes().decode("utf-8-sig").replace("\r\n", "\n")
    lines = text.split("\n")
    if not lines or lines[0] != FENCE:
        raise ValueError("RECORD_FILE_HEADER_MISSING")
    header: dict[str, Any] = {}
    for number, line in enumerate(lines[1:], start=2):
        if line == FENCE:
            if not isinstance(header.get("id"), str):
                raise ValueError("RECORD_FILE_ID_INVALID")
            from memorive.platform.records.lines import _key, newer
            (_NEWER_NOTES.add if newer(header) else _NEWER_NOTES.discard)(_key(path))
            return Note(header, "\n".join(lines[number:]))
        key, separator, value = line.partition(": ")
        if not separator or _KEY.fullmatch(key) is None:
            raise ValueError(f"RECORD_FILE_HEADER_INVALID:{number}")
        try:
            header[key] = json.loads(value)
        except ValueError:
            raise ValueError(f"RECORD_FILE_HEADER_INVALID:{number}") from None
    raise ValueError("RECORD_FILE_HEADER_UNCLOSED")


def write_note(path: Path | str, header: Mapping[str, Any], body: str) -> None:
    """Write a note whole; one a later version wrote (read_note saw its schema) is not written over."""
    from memorive.platform.records.lines import _key
    if _key(path) in _NEWER_NOTES:
        raise ValueError("RECORD_SCHEMA_NEWER")
    write_atomic(Path(path), encode_note(header, body))


def move_to_history(path: Path | str) -> Path:
    """Move a replaced version, unchanged, into history/ next to it; returns where it now is."""
    source = Path(path)
    target = source.parent / "history" / source.name
    target_io = windows_io_path(target)
    if target_io.exists():
        raise ValueError("RECORD_HISTORY_TAKEN")
    target_io.parent.mkdir(parents=True, exist_ok=True)
    os.replace(windows_io_path(source), target_io)
    note_undo(lambda: os.replace(target_io, windows_io_path(source)))
    return target
