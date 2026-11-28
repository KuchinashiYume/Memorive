"""Originals held elsewhere: a PDF from Zotero or Obsidian that memo processes but does not keep (DATA_FILES.md).

The research workspace hands such a paper to the inbox with a record of where it is (held_elsewhere): the app, its
item, the path, sha256 and size. Processing works on the inbox's own copy, as for any paper; once the job has
succeeded that copy and the paper's [PDF] names are taken away, and the paper's original is the file in the other
app. Whoever needs the original asks state(): present (the file is there with the bytes processed), missing (memo
gives only the text it kept, and says it cannot go back to the original now) or changed (marked "source changed,
check again"; processing it again is the user's choice). Callers: the inbox (import, duplicates), the worker
(after success, retries), the library (listing, opening the original), storage (working copies).
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import threading
from typing import Any, Mapping

from memorive.platform.windows_paths import windows_io_path

HELD_BY = ('zotero', 'obsidian')
PRESENT, MISSING, CHANGED = 'present', 'missing', 'changed'
_SHA = re.compile(r'[0-9A-Fa-f]{64}')
_KEYS = {'held_by', 'path', 'sha256', 'bytes', 'item', 'attachment', 'library', 'bibliographic'}
_BIBLIOGRAPHIC = {'surname', 'year', 'doi', 'item'}


def checked(value: Any) -> dict | None:
    """A held_elsewhere record as the inbox keeps it (sha256 in capitals), or None; ValueError when it is not one."""
    if value is None:
        return None
    if not isinstance(value, Mapping) or set(value) - _KEYS or value.get('held_by') not in HELD_BY:
        raise ValueError('INBOX_HELD_ELSEWHERE_INVALID')
    path, sha256, size = value.get('path'), value.get('sha256'), value.get('bytes')
    if not isinstance(path, str) or not Path(path).is_absolute() or not isinstance(sha256, str) \
            or not _SHA.fullmatch(sha256) or type(size) is not int or size < 0:
        raise ValueError('INBOX_HELD_ELSEWHERE_INVALID')
    record = {'held_by': value['held_by'], 'path': path, 'sha256': sha256.upper(), 'bytes': size}
    for key in ('item', 'attachment', 'library'):
        if value.get(key) is not None:
            if not isinstance(value[key], str) or len(value[key]) > 200:
                raise ValueError('INBOX_HELD_ELSEWHERE_INVALID')
            record[key] = value[key]
    bibliographic = value.get('bibliographic')
    if bibliographic is not None:
        if not isinstance(bibliographic, Mapping) or set(bibliographic) - _BIBLIOGRAPHIC \
                or any(not isinstance(v, str) or len(v) > 300 for v in bibliographic.values()):
            raise ValueError('INBOX_HELD_ELSEWHERE_INVALID')
        record['bibliographic'] = {k: v for k, v in bibliographic.items() if v}
    return record


_SEEN: dict[tuple[str, int, int], str] = {}  # (path, size, mtime) -> sha256: a listing asks for many papers
_SEEN_LOCK = threading.Lock()


def _sha256(path: Path, size: int, mtime: int) -> str:
    key = (str(path), size, mtime)
    with _SEEN_LOCK:
        if key in _SEEN:
            return _SEEN[key]
    digest = hashlib.sha256()
    with windows_io_path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    value = digest.hexdigest().upper()
    with _SEEN_LOCK:
        _SEEN[key] = value
    return value


def state(record: Mapping[str, Any]) -> str:
    """present, missing or changed: whether the original is still the file that was processed."""
    path = Path(record['path'])
    try:
        found = os.stat(windows_io_path(path))
        if not windows_io_path(path).is_file():
            return MISSING
        if found.st_size != record['bytes']:
            return CHANGED
        return PRESENT if _sha256(path, found.st_size, found.st_mtime_ns) == str(record['sha256']).upper() else CHANGED
    except FileNotFoundError:
        return MISSING
    except OSError:  # a drive not there, a file held so it cannot be read: not reachable now
        return MISSING


def surname_of(author: str) -> str:
    """The family name in an author as the Zotero companion gives it: "Smith, John", "John Smith" or one name."""
    author = ' '.join(str(author).split())
    if ',' in author:
        return author.split(',', 1)[0].strip()
    return author.rsplit(' ', 1)[-1] if ' ' in author else author


def year_of(value: str) -> str:
    found = re.search(r'(1[5-9]|20)\d\d', str(value or ''))
    return found.group(0) if found else ''
