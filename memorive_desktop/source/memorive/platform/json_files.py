"""Canonical JSON (sorted keys, compact, UTF-8; NaN and infinity refused), its upper-case SHA-256, and
JSON files replaced whole, so a reader never sees half a file. Used by the settings, model
execution, the reply size rule, the exam contracts and the browser companion.

Some packages keep an encoder without the NaN check. They are not merged here: the results differ
for non-finite numbers.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any, Callable, Mapping
import uuid

from memorive.platform.windows_paths import windows_io_path


def canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def canonical_sha256(value: Any) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest().upper()


def write_json_atomic(path: Path, payload: Mapping[str, Any], before_replace: Callable | None = None) -> None:
    """before_replace(stage, temporary) runs just before the move (the settings store's tests inject faults
    there).
    """
    encoded = canonical_json_bytes(dict(payload)) + b"\n"
    # Same folder, short name: Windows installations may still enforce MAX_PATH.
    temporary = path.parent / f".{uuid.uuid4().hex}.tmp"
    stream = temporary.open("xb")
    try:
        with stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        if before_replace is not None:
            before_replace("before_replace", temporary)
        os.replace(temporary, path)
    except BaseException:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            # Preserve the write, callback or publication error that caused cleanup.
            pass
        raise


def write_json_indented(path: Path, payload: dict[str, Any]) -> None:
    """Indented JSON replaced whole, for the profile, UI state, desk assistant and browser companion
    files. Unlike write_json_atomic it takes at most 4 MiB, handles long paths, needs the parent folder
    to exist, and lets NaN and infinity through, which the strict encoder refuses.
    """
    encoded = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8") + b"\n"
    if len(encoded) > 4 * 1024 * 1024:
        raise ValueError("JSON_EXPORT_TOO_LARGE")
    path = Path(path).resolve(strict=False)
    target_io = windows_io_path(path)
    if not windows_io_path(path.parent).is_dir():
        raise ValueError("JSON_EXPORT_PARENT_MISSING")
    temporary = path.parent / f".json.{os.getpid()}.{uuid.uuid4().hex}.tmp"
    temporary_io = windows_io_path(temporary)
    try:
        with temporary_io.open("xb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_io, target_io)
    finally:
        if temporary_io.exists():
            temporary_io.unlink()


def lenient_sha256(value: Any) -> str:
    """Unlike canonical_sha256 it lets NaN and infinity through; the desktop and the desk assistant hash
    their receipts and projections with it.
    """
    body = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(body).hexdigest().upper()
