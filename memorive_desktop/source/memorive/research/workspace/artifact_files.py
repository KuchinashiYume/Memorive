"""The material of research projects kept in files (DATA_FILES.md): in each project's folder

  materials.jsonl            one line per change of a material's row (its body as it is), the last line counts
  materials/<id>.jsonl       the material's excerpts (rows of the chunks table) as they are now, one per line

Saved answers and knowledge cite excerpts by id, and an earlier version may have cut a text otherwise, so the
excerpts are kept as they were made rather than cut again on a rebuild. Material of a temporary conversation is
not kept: it ends with the conversation. Registered in file_kinds.py; Store.tx hands this kind every material whose
excerpts a transaction changed, also where the material's row did not change (watches).
"""
import hashlib
import json

from memorive.platform.records.authors import program
from memorive.platform.records.datafiles import Entry
from memorive.platform.records.lines import append, current, encode_line, read_lines, remove_file, write_atomic
from memorive.platform.windows_paths import windows_io_path

SCHEMA = 1
CHUNK_COLUMNS = ('id', 'artifact_id', 'project', 'text', 'line_start', 'line_end', 'page', 'hash')


def _fingerprint(entry):
    return entry.revision, hashlib.sha256(json.dumps(entry.body, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()


class ArtifactFiles:
    kind = 'artifact'
    watches = {'chunks': 'artifact_id'}  # excerpts are written with SQL of their own in six places

    def __init__(self, projects):
        self.projects = projects  # the ProjectFiles of the same DataFiles: material lies in its project's folder
        self._written = {}  # material id -> fingerprint of its last line, read from the files once per folder
        self._read_folders = set()

    def keeps(self, body):
        return not (body or {}).get('temporary_thread')

    def _folder(self, files, project):
        folder = self.projects.folder(files, project, None)
        if folder not in self._read_folders:
            self._read_folders.add(folder)
            for entry, _path in self._entries(files, folder):
                self._written[entry.id] = _fingerprint(entry)
        return folder

    def write(self, files, entry):
        folder = self._folder(files, entry.project)
        path = folder / 'materials.jsonl'
        if self._written.get(entry.id) != _fingerprint(entry):
            append(path, {'id': entry.id, 'kind': 'material', 'schema': SCHEMA, 'at': entry.updated, 'by': program(),
                          'project': entry.project,
                          'revision': entry.revision, 'updated': entry.updated, 'body': dict(entry.body)})
            self._written[entry.id] = _fingerprint(entry)
        self._write_excerpts(files, folder, entry.id)
        return path

    def _write_excerpts(self, files, folder, identity):
        rows = files.transaction.execute(
            f"SELECT {','.join(CHUNK_COLUMNS)} FROM chunks WHERE artifact_id=? ORDER BY id", (identity,)).fetchall()
        path = folder / 'materials' / f'{identity}.jsonl'
        if not rows:
            remove_file(path)
            return
        data = b''.join(encode_line(dict(zip(CHUNK_COLUMNS, row), kind='excerpt', schema=SCHEMA)) for row in rows)
        target = windows_io_path(path)
        if not target.exists() or target.read_bytes() != data:
            write_atomic(path, data)

    def remove(self, files, entry):
        folder = self._folder(files, entry.project)
        append(folder / 'materials.jsonl', {'id': entry.id, 'kind': 'material', 'schema': SCHEMA, 'at': entry.updated,
                                            'by': program(), 'project': entry.project,
                                            'revision': entry.revision, 'updated': entry.updated, 'deleted': True})
        self._written.pop(entry.id, None)
        remove_file(folder / 'materials' / f'{entry.id}.jsonl')

    def _entries(self, files, folder):
        path = folder / 'materials.jsonl'
        lines = read_lines(path)
        for problem in lines.problems:
            files.problem(f'MATERIAL_LINE_DAMAGED:{files.relative(path)}:{problem}')
        for record in current(lines.records).values():
            if record.get('deleted'):
                yield Entry('artifact', record['id'], record['project'], None, record['revision'], record['updated']), path
                continue
            try:
                yield Entry('artifact', record['id'], record['project'], record['body'], record['revision'], record['updated']), path
            except KeyError:
                files.problem(f'MATERIAL_LINE_INVALID:{files.relative(path)}:{record.get("id")}')

    def read(self, files):
        for folder in sorted(set(self.projects.known(files).values())):
            yield from self._entries(files, folder)

    def restored(self, files, entry, db):
        """The material's excerpts as its file holds them; none when it has no file."""
        path = self.projects.folder(files, entry.project, None) / 'materials' / f'{entry.id}.jsonl'
        lines = read_lines(path)
        for problem in lines.problems:
            files.problem(f'EXCERPT_LINE_DAMAGED:{files.relative(path)}:{problem}')
        from memorive.research.workspace.store import digest
        kept = []
        for record in lines.records:
            # Every excerpt is stored with the hash of its text (digest): a line whose text was changed by hand,
            # or that belongs to another material, is not taken as the words of this one.
            if (record.get('artifact_id') != entry.id or not isinstance(record.get('text'), str)
                    or record.get('hash') != digest(record['text'])):
                files.problem(f'EXCERPT_NOT_TAKEN:{files.relative(path)}:{record.get("id")}')
                continue
            kept.append(record)
        db.execute('DELETE FROM chunks WHERE artifact_id=?', (entry.id,))
        db.executemany(f"INSERT OR REPLACE INTO chunks({','.join(CHUNK_COLUMNS)}) VALUES({','.join('?' * len(CHUNK_COLUMNS))})",
                       [tuple(record.get(column) for column in CHUNK_COLUMNS) for record in kept])
        binding = (entry.body or {}).get('source_binding') or {}
        if binding.get('source_id') and binding.get('connection_id'):
            _document_from_binding(db, entry, binding)


def _document_from_binding(db, entry, binding):
    """The row of the document a material came in with through a connection (Zotero, Obsidian), when the database
    has none: a lost database is made again from the files, and that row is not kept in files. It holds what reading
    the material's excerpts needs; the next look at the connection writes the whole row. A material brought in before
    its binding kept the file's hash gives a row without the file: its excerpts are then checked on their own."""
    from memorive.research.workspace.store import packed
    row = db.execute("SELECT body,revision FROM objects WHERE kind='connector_document' AND id=?", (binding['source_id'],)).fetchone()
    if row is not None:
        body = json.loads(row['body'])
        if not body.get('restored_from_files') or entry.id in body['artifact_ids']:
            return
        body['artifact_ids'].append(entry.id)
    else:
        body = {'connection_id': binding['connection_id'], 'project': entry.project, 'document_id': binding.get('document_id'),
                'source_id': binding['source_id'], 'source_key': binding.get('source_key') or binding['source_id'],
                'title': binding.get('title') or entry.body.get('title', ''), 'artifact_ids': [entry.id], 'state': 'unavailable',
                'fingerprint': None, 'restored_from_files': True, 'updated_at': entry.updated}  # no fingerprint: the next preview brings it in again
        if binding.get('file_hash') and binding.get('original_path'):
            body.update(path=binding['original_path'], file_hash=binding['file_hash'])
    if entry.body.get('state') == 'active':
        body['state'] = 'active'
    db.execute('INSERT OR REPLACE INTO objects VALUES(?,?,?,?,?,?)',
               ('connector_document', binding['source_id'], entry.project, packed(body), row['revision'] if row else 1, entry.updated))
