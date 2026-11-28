"""Small records of a research project kept in files as they are (DATA_FILES.md): records/<kind>.jsonl in the
project's folder, or in global/ for a record of no project. Each change of a row is one line with its body,
revision and time of change; the last line counts; a deleted row gets a line that says so.

The kinds (file_kinds.py): the project's research topic and its earlier versions (what the user said, marked as
rejected or resolved), the user's corrections of a document's metadata and their history, the ranking weights
and their history, and the connections to Zotero and Obsidian.
"""
import hashlib
import json

from memorive.platform.records.authors import program
from memorive.platform.records.datafiles import Entry
from memorive.platform.records.lines import append, current, encode_line, read_lines, write_atomic

SCHEMA = 1


def _fingerprint(entry):
    return entry.revision, hashlib.sha256(json.dumps(entry.body, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()


class RowFiles:
    def __init__(self, kind, projects):
        self.kind = kind
        self.projects = projects  # the ProjectFiles of the same DataFiles
        self._written = {}  # (folder, id) -> fingerprint of its last line, read once per folder
        self._read_folders = set()

    def _path(self, files, project):
        folder = files.path_for('GLOBAL') if project == '' else self.projects.folder(files, project, None)
        path = folder / 'records' / f'{self.kind}.jsonl'
        if path not in self._read_folders:
            self._read_folders.add(path)
            for entry, _path in self._entries(files, path):
                if entry.body is not None:
                    self._written[entry.id] = _fingerprint(entry)
        return path

    def _line(self, entry, **extra):
        return dict({'id': entry.id, 'kind': self.kind, 'schema': SCHEMA, 'at': entry.updated, 'by': program(),
                     'project': entry.project, 'revision': entry.revision, 'updated': entry.updated}, **extra)

    def write(self, files, entry):
        path = self._path(files, entry.project)
        if self._written.get(entry.id) != _fingerprint(entry):
            append(path, self._line(entry, body=dict(entry.body)))
            self._written[entry.id] = _fingerprint(entry)
        return path

    def forget_older(self, files, entry):
        """Rewrite the file with only the last line of this record: what it said before goes (Store.forgetting)."""
        path = self._path(files, entry.project)
        lines = read_lines(path)
        last = {record['id']: index for index, record in enumerate(lines.records)}
        kept = [record for index, record in enumerate(lines.records) if record['id'] != entry.id or last[entry.id] == index]
        if len(kept) != len(lines.records) or lines.problems:
            write_atomic(path, b''.join(encode_line(record) for record in kept))

    def remove(self, files, entry):
        append(self._path(files, entry.project), self._line(entry, deleted=True))
        self._written.pop(entry.id, None)

    def _entries(self, files, path):
        lines = read_lines(path)
        for problem in lines.problems:
            files.problem(f'RECORD_LINE_DAMAGED:{files.relative(path)}:{problem}')
        for record in current(lines.records).values():
            try:
                body = None if record.get('deleted') else record['body']
                yield Entry(self.kind, record['id'], record['project'], body, record['revision'], record['updated']), path
            except KeyError:
                files.problem(f'RECORD_LINE_INVALID:{files.relative(path)}:{record.get("id")}')

    def read(self, files):
        folders = [files.path_for('GLOBAL')] + sorted(set(self.projects.known(files).values()))
        for folder in folders:
            yield from self._entries(files, folder / 'records' / f'{self.kind}.jsonl')
