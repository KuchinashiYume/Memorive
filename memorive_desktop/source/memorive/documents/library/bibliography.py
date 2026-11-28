"""The bibliography and short name of each paper (DATA_FILES.md): library/bibliography.jsonl.

A paper keeps its id DOC_<16 hex of its sha256> (platform/naming.py); people read its short name, "Zhang2024 Sleep
and memory". This file keeps, for each paper (its id is the PDF's sha256 in capitals), one line record per change:
the title, Zotero's creators, the year, the DOI, Zotero's library, item and attachment keys and Short Title, the
short name made from them, and the user's own short name when they changed it. The last line of an id counts.

Written by the window process only: the Zotero or Obsidian connection when it hands a paper over (remember), the
library when the user renames a paper (rename). The user's name wins over the made one and a later sync keeps it;
renaming to "" goes back to the made one. A paper with no line here (dropped into the inbox) shows a short title
from its file name. Folder names do not change with the short name.
"""
from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import re
import threading
from typing import Any, Mapping

from memorive.platform import naming
from memorive.platform.records.lines import append, current, read_lines

KIND, SCHEMA = 'paper_bibliography', 1
PROGRAM, USER = {'as': 'program', 'who': 'memo'}, {'as': 'user', 'who': 'user'}
SHORT_NAME_MAX = 200
_SHA = re.compile(r'[0-9A-F]{64}')
_KEPT = ('title', 'creators', 'year', 'doi', 'short_title', 'zotero', 'short_name', 'edited_short_name')


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


class PaperBibliography:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self._lock = threading.RLock()  # also around a change: a sync and a rename at once keep the user's name
        self._read: tuple[tuple, dict] | None = None
        self.problems: list[str] = []

    def all(self) -> dict[str, dict]:
        """Each paper's record as it is now, by its sha256; read again when the file changed."""
        try:
            found = os.stat(self.path)
            state = (found.st_mtime_ns, found.st_size)
        except OSError:
            return {}
        with self._lock:
            if self._read is None or self._read[0] != state:
                lines = read_lines(self.path)
                self.problems = list(lines.problems)
                self._read = (state, {k: v for k, v in current(lines.records).items() if v.get('kind') == KIND})
            return self._read[1]

    def of(self, sha256: str) -> dict | None:
        return self.all().get(str(sha256).upper())

    def _write(self, record: Mapping[str, Any]) -> dict:
        record = dict(record, at=_now())
        append(self.path, record)
        return record

    def remember(self, sha256: str, *, title: str, creators=(), year: str = '', date: str = '', doi: str = '',
                 short_title: str = '', zotero: Mapping[str, str] | None = None) -> dict:
        """The bibliography an app gave for a paper, and the short name made from it; the user's name is kept."""
        sha256 = str(sha256).upper()
        if not _SHA.fullmatch(sha256):
            raise ValueError('LIBRARY_BIBLIOGRAPHY_SOURCE_INVALID')
        creators = [dict(c) for c in creators if isinstance(c, Mapping)]
        kept_year = naming.publication_year(year, date)
        made = naming.short_name(naming.family_name(creators), kept_year, naming.short_title(title, short_title))
        record = {'id': sha256, 'kind': KIND, 'schema': SCHEMA, 'by': dict(PROGRAM), 'source_sha256': sha256,
                  'title': str(title or ''), 'creators': creators, 'year': kept_year, 'doi': str(doi or ''),
                  'short_title': str(short_title or ''), 'zotero': dict(zotero or {}), 'short_name': made}
        with self._lock:
            old = self.of(sha256) or {}
            if old.get('edited_short_name'):
                record['edited_short_name'] = old['edited_short_name']
            if old and all(old.get(k) == record.get(k) for k in _KEPT):
                return old  # nothing new: no line
            return self._write(record)

    def rename(self, sha256: str, name: str, *, file_name: str = '') -> dict:
        """The user's short name of a paper; "" goes back to the one made from its bibliography or file name."""
        sha256 = str(sha256).upper()
        if not _SHA.fullmatch(sha256) or not isinstance(name, str):
            raise ValueError('LIBRARY_SHORT_NAME_INVALID')
        name = ' '.join(name.split())
        if len(name) > SHORT_NAME_MAX or any(ord(c) < 0x20 for c in name):
            raise ValueError('LIBRARY_SHORT_NAME_INVALID')
        with self._lock:
            old = self.of(sha256) or {'id': sha256, 'kind': KIND, 'schema': SCHEMA, 'source_sha256': sha256,
                                      'short_name': naming.short_name_of_file(file_name)}
            record = {k: v for k, v in old.items() if k not in ('at', 'by', 'edited_short_name')}
            record['by'] = dict(USER)
            if name:
                record['edited_short_name'] = name
            return self._write(record)


def shown(record: Mapping[str, Any] | None, file_name: str = '') -> dict:
    """What the library shows of a paper: its short name, whether the user set it, and its bibliography."""
    if not record:
        return {'short_name': naming.short_name_of_file(file_name), 'short_name_edited': False}
    # "Kim, Ada" as Zotero shows a two-field name; an institution's one-field name as it is
    names = [', '.join(part for part in (c.get('lastName'), c.get('firstName')) if part) or str(c.get('name') or '')
             for c in record.get('creators') or []]
    return {
        'short_name': record.get('edited_short_name') or record.get('short_name') or naming.short_name_of_file(file_name),
        'short_name_edited': bool(record.get('edited_short_name')),
        'bibliography': {'title': record.get('title', ''), 'authors': [n for n in names if n], 'year': record.get('year', ''),
                         'doi': record.get('doi', ''), 'zotero': dict(record.get('zotero') or {})},
    }
