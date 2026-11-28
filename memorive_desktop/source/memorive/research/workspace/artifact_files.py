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
import uuid

from memorive.platform.records.authors import program
from memorive.platform.records.datafiles import Entry
from memorive.platform.records.lines import append, current, encode_line, read_lines, remove_file, write_atomic
from memorive.platform.windows_paths import windows_io_path

SCHEMA = 1
CHUNK_COLUMNS = ('id', 'artifact_id', 'project', 'text', 'line_start', 'line_end', 'page', 'hash')


def _fingerprint(entry):
    return entry.revision, hashlib.sha256(json.dumps(entry.body, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()


def _excerpt_file(path, head_only=False):
    """The set an excerpt file names in its first line (None for a file written before sets, or for no file) and,
    unless head_only, the file's excerpt lines as bytes."""
    try:
        with windows_io_path(path).open('rb') as stream:
            first = stream.readline()
            rest = None if head_only else stream.read()
    except OSError:
        return None, None
    try:
        head = json.loads(first.decode('utf-8'))
    except (UnicodeDecodeError, ValueError):
        head = None
    if isinstance(head, dict) and head.get('kind') == 'excerpts':
        return head.get('set'), rest
    return None, (None if head_only else first + rest)


class ArtifactFiles:
    kind = 'artifact'
    watches = {'chunks': 'artifact_id'}  # excerpts are written with SQL of their own in six places

    def __init__(self, projects):
        self.projects = projects  # the ProjectFiles of the same DataFiles: material lies in its project's folder
        self._written = {}  # material id -> fingerprint of its last line, read from the files once per folder
        self._sets = {}  # material id -> the set of excerpts its line, as read, goes with
        self._read_folders = set()

    def keeps(self, body):
        return not (body or {}).get('temporary_thread')

    def _folder(self, files, project):
        folder = self.projects.folder(files, project, None)
        if folder not in self._read_folders:
            self._read_folders.add(folder)
            for entry, _path in self._entries(files, folder):
                if entry.body is not None:
                    self._written[entry.id] = _fingerprint(entry) + (self._sets.get(entry.id),)
        return folder

    def write(self, files, entry):
        """The material's line first, then its excerpts. The line names the set of excerpts it goes with (excerpts),
        and the excerpt file names its set in its first line: a crash between the two leaves the file of the set
        before, and reading takes the line of that set (_entries), never the new line with the old excerpts."""
        folder = self._folder(files, entry.project)
        path = folder / 'materials.jsonl'
        excerpts_path = folder / 'materials' / f'{entry.id}.jsonl'
        rows = files.transaction.execute(
            f"SELECT {','.join(CHUNK_COLUMNS)} FROM chunks WHERE artifact_id=? ORDER BY id", (entry.id,)).fetchall()
        excerpts = b''.join(encode_line(dict(zip(CHUNK_COLUMNS, row), kind='excerpt', schema=SCHEMA)) for row in rows)
        held_set, held = _excerpt_file(excerpts_path)
        same = bool(rows) and held == excerpts
        excerpt_set = (held_set if same and held_set else 'set_' + uuid.uuid4().hex) if rows else None
        fingerprint = _fingerprint(entry) + (excerpt_set,)  # as _folder notes the last line of each material
        if self._written.get(entry.id) != fingerprint:
            append(path, {'id': entry.id, 'kind': 'material', 'schema': SCHEMA, 'at': entry.updated, 'by': program(),
                          'project': entry.project, 'revision': entry.revision, 'updated': entry.updated,
                          'excerpts': excerpt_set, 'body': dict(entry.body)})
            self._written[entry.id] = fingerprint
        if not rows:
            remove_file(excerpts_path)
        elif not same or held_set != excerpt_set:
            head = encode_line({'id': entry.id + '.excerpts', 'kind': 'excerpts', 'schema': SCHEMA, 'set': excerpt_set,
                                'at': entry.updated, 'by': program()})
            write_atomic(excerpts_path, head + excerpts)
        return path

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
        lines_of = {}
        for record in lines.records:
            lines_of.setdefault(record['id'], []).append(record)
        for record in current(lines.records).values():
            if record.get('deleted'):
                yield Entry('artifact', record['id'], record['project'], None, record['revision'], record['updated']), path
                continue
            held_set, _held = _excerpt_file(folder / 'materials' / f'{record["id"]}.jsonl', head_only=True)
            if held_set is not None and record.get('excerpts') != held_set:
                # The excerpts of this line were not written (a crash between the two files): the line of the set the
                # file holds is the material as it was.
                earlier = [r for r in lines_of[record['id']] if r.get('excerpts') == held_set and not r.get('deleted')]
                if earlier:
                    record = earlier[-1]
                else:
                    files.problem(f'MATERIAL_EXCERPTS_NOT_PAIRED:{files.relative(path)}:{record["id"]}')
            self._sets[record['id']] = record.get('excerpts')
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
            if record.get('kind') == 'excerpts':
                continue  # the first line: which set of excerpts the file holds (write)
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
