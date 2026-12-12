"""Connected apps (Zotero, Obsidian, a folder, a bibliography file). A connection is a folder of one
project where the app keeps papers:
- preview() shows what is new, updated, unchanged or cannot come in, and why
- commit() indexes the chosen ones in a resumable job; each paper becomes a connector_document whose
  file, bibliography, annotations (an excerpt each) and reading note are separate material
  (source_binding.material)
- the companion's connector.* calls (companion.py) come from outside, so _item and companion.py check
  all they send; it reads outputs, writes a managed note block (writeback_prepare, writeback_ack) and
  queues actions, which pump() runs (desktop_connections.py)
- batch_processing.py previews processing a batch of its papers, each only when it needs to be, and
  queues the ones the person chooses as such actions
"""
import collections,copy,itertools,os,re,sqlite3,time
from contextlib import nullcontext
from datetime import datetime,timezone
from memorive.platform.language import freeze
from memorive.platform.language.text import choose
from pathlib import Path
from memorive.research.workspace.store import digest,uid,now
from memorive.research.workspace import companion
from memorive.research.workspace import answer_versions,batch_processing,connected_notes,private_notes
from memorive.research.workspace.evidence import PART_MARKER,library_artifact,place_in_app
from memorive.research.workspace.material_files import connected_path
from memorive.research.workspace.bibliography import parse
from memorive.platform.windows_paths import windows_io_path

PROVIDERS={'obsidian','zotero','folder','bibliography'}
FORMATS={'.pdf','.md','.txt'}
DESKTOP=frozenset('memo.connections_state memo.connection_save memo.connection_preview memo.connection_commit memo.connection_retry memo.connection_refresh memo.connection_export memo.connection_queue memo.connection_outputs memo.connection_action_retry memo.connections_waiting memo.connection_waiting memo.connection_dismiss memo.connection_remove memo.connection_batch_preview memo.connection_batch_commit'.split())
ITEM_FIELDS={'source_key','title','authors','year','doi','abstract','path','item_key','attachment_key','library_id','version',
             'annotations','warnings','attachment_suggestions','group_id','note_key','note','tags','citation_key','problem',
             'creators','short_title','date'}
# creators: Zotero's own, {creatorType, lastName, firstName} or {creatorType, name} (one field: an institution), which
# the paper's short name takes the first author's family name from (platform/naming.py); an older companion sends only
# authors, strings that join the names.
CREATOR_FIELDS={'creatorType','lastName','firstName','name'}
MAX_ANNOTATIONS,MAX_ANNOTATION_CHARS=2000,8000
MAX_FILE_BYTES=24*1024*1024
MAX_NOTE_CHARS=2*1024*1024


def limited(value, maximum=1000):
    if not isinstance(value, str) or len(value) > maximum:
        raise ValueError('CONNECTOR_TEXT_INVALID')
    return value


def shortened(value, maximum, warnings):
    if not isinstance(value, str):
        raise ValueError('CONNECTOR_TEXT_INVALID')
    if len(value) > maximum:
        warnings.append('FIELD_SHORTENED')
    return value[:maximum]


class Blocked(ValueError):
    """One paper cannot be brought in, for a reason its user can do something about; the others can."""


def immutable_file(path, text):
    """Write text to path once; a file already there must hold the same text."""
    data = text.encode('utf-8')
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open('xb') as stream:
            stream.write(data)
    except FileExistsError:
        if path.read_bytes() != data:
            raise ValueError('IMMUTABLE_SOURCE_CONFLICT')
    return path


def process_identity(pid):
    """Read-only process identity; never signal or terminate another process."""
    if os.name != 'nt':
        try:
            os.kill(pid, 0)
            return str(pid)
        except ProcessLookupError:
            return None
        except PermissionError:
            return 'unknown'
    import ctypes
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.GetProcessTimes.argtypes = [ctypes.c_void_p] + [ctypes.c_void_p] * 4
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return 'unknown' if ctypes.get_last_error() == 5 else None
    try:
        values = [ctypes.c_uint64() for _ in range(4)]
        if not kernel.GetProcessTimes(handle, *[ctypes.byref(v) for v in values]):
            return 'unknown'
        return str(values[0].value)
    finally:
        kernel.CloseHandle(handle)


def managed_block(source_id):
    return '<!-- memo:' + source_id + ':start -->', '<!-- memo:' + source_id + ':end -->'


def annotations_text(row, language):
    """(the annotations of a paper as one text, {first line: the annotation}): each is an excerpt of its own, with its page."""
    highlighted = choose(language, '原文高亮：', 'Highlighted in the paper: ', '原文のハイライト：')
    comment = choose(language, '读者评论：', "Reader's comment: ", '読者のコメント：')
    lines, places = [], {}
    for annotation in row['annotations']:
        said = [highlighted + annotation['text']] if annotation['text'].strip() else []
        said += [comment + annotation['comment']] if annotation['comment'].strip() else []
        if not said:
            continue
        lines.append('<!-- memorive:page:' + str(annotation['page']) + ' -->' if annotation['page'] else PART_MARKER)
        places[str(len(lines) + 1)] = {'key': annotation['id'], 'highlight': annotation['text'], 'comment': annotation['comment']}
        lines += [line for text in said for line in text.splitlines()]
    return '\n'.join(lines) + '\n', places


class Connections:
    def __init__(self, workspace):
        self.ws = workspace
        self.store = workspace.store
        # Set by desktop_connections.py: processing a PDF runs only in the desktop app.
        self.processing_submit = None
        self.processing_status = None
        self.processing_retry = None
        # An analysis asked of a card: the desktop queues it (desktop_connections.py bind) and follows its task.
        self.analysis_submit = None
        self.processing_bibliography = None  # a processed paper's bibliography changed in the app: its short name follows
        # What a batch of papers would run (batch_processing.py): the job shape a task started now freezes, and whether
        # the library has a card of a file (by its sha256).
        self.processing_plan = None
        self.has_card = None
        self.on_waiting = None  # called by the desktop's pump when an app sent papers to look through (product_api.py)
        self.said_online, self.said_waiting = float('-inf'), set()

    def connection(self, connection_id, enabled=True, db=None):
        row = self.store.get('connection', connection_id, db=db)
        if not row:
            raise ValueError('CONNECTION_NOT_FOUND')
        if enabled and not row['enabled']:
            raise ValueError('CONNECTION_DISABLED')
        return row

    def save(self, project, name, provider, root, connection_id=None, expected_revision=0, enabled=True, writeback=False,
             attachment_roots=None):
        """Create or change a connection. Its folder, project and app cannot change; make a new one. attachment_roots:
        folders outside its own where the app keeps attachments as well (Zotero's linked files)."""
        if not self.store.get('project', project):
            raise ValueError('PROJECT_NOT_FOUND')
        if provider not in PROVIDERS or type(enabled) is not bool or type(writeback) is not bool:
            raise ValueError('CONNECTION_INVALID')
        folder = Path(root).resolve(strict=True)
        if not folder.is_dir() or folder.parent == folder or folder.name.startswith('.'):
            raise ValueError('CONNECTION_ROOT_INVALID')
        name = limited(name, 160).strip()
        if not name:
            raise ValueError('CONNECTION_NAME_REQUIRED')
        added = []
        for other in attachment_roots or []:
            other = Path(other).resolve(strict=True)
            if provider != 'zotero' or not other.is_dir() or other.parent == other or other.name.startswith('.'):
                raise ValueError('CONNECTION_ROOT_INVALID')
            added.append(str(other))
        identity = connection_id or uid('conn_')
        old = self.store.get('connection', identity)
        if old and (old['root'] != str(folder) or old['project'] != project or old['provider'] != provider):
            raise ValueError('CONNECTION_SCOPE_IMMUTABLE_CREATE_NEW')
        capabilities = {'selected_files': True, 'bibliography': True, 'annotations': provider == 'zotero',
                        'managed_note_writeback': provider in {'obsidian', 'zotero'}, 'file_export': True,
                        'change_watch': 'explicit_selected_sources', 'short_chat': 'memo_desktop_queue',
                        'scientific_approval': False}
        return self.store.put('connection', identity, project, {
            'project': project, 'name': name, 'provider': provider, 'root': str(folder), 'enabled': enabled,
            # The app may name its files through a folder link the user chose (safe_path takes both). The window gives an edited
            # connection's folder as it is stored, which is where the link leads.
            'root_as_chosen': (old or {}).get('root_as_chosen') or str(Path(root).absolute()), 'attachment_roots': added,
            'writeback': writeback, 'created_at': (old or {}).get('created_at', now()), 'capabilities': capabilities},
            expected=expected_revision)

    def state(self, project='default', connection_id=None):
        if not self.store.get('project', project):
            raise ValueError('PROJECT_NOT_FOUND')
        connections = self.store.list('connection', project)
        if connection_id:
            connection = self.connection(connection_id, False)
            if connection['project'] != project:
                raise ValueError('PROJECT_SCOPE_MISMATCH')
            connections = [connection]
        accepted = {c['id'] for c in connections}
        # A job still RUNNING whose process is gone was interrupted.
        for job in self.store.list('connector_job', project):
            if job['connection_id'] not in accepted or job['status'] != 'RUNNING' or not job.get('owner_pid'):
                continue
            identity = process_identity(job['owner_pid'])
            if identity != 'unknown' and identity != job.get('owner_identity'):
                with self.store.tx() as db:
                    current = self.store.get('connector_job', job['id'], db=db)
                    if current['status'] == 'RUNNING' and current.get('owner_identity') == job.get('owner_identity'):
                        self.store.put('connector_job', job['id'], project, dict(current, status='INTERRUPTED'), db=db)
        return {'connections': connections,
                'documents': [r for r in self.store.list('connector_document', project)
                              if r['connection_id'] in accepted and r['state'] != 'removed'],
                'previews': [r for r in self.all_waiting() if r['connection_id'] in accepted],
                'jobs': [r for r in self.store.list('connector_job', project) if r['connection_id'] in accepted][:60],
                'actions': [r for r in self.store.list('connector_action', project) if r['connection_id'] in accepted][:40],
                'desktop_online': self.desktop_online(),
                'writebacks': [r for r in self.store.list('connector_writeback', project) if r['connection_id'] in accepted]}

    def desktop_online(self):
        return time.time() - float((self.store.get('connector_host', 'desktop') or {}).get('heartbeat', 0)) < 8

    def _path(self, connection, path):
        path = Path(path)
        if not path.is_absolute():
            path = Path(connection['root']) / path
        return connected_path(connection, path)

    def _key(self, connection, path):
        """How a file of the app is known: by its place below the connection's folder (also when it is named through the link
        the folder was chosen by), or as it is."""
        path = Path(path)
        below = next((r for r in (connection['root'], connection.get('root_as_chosen')) if r and path.is_relative_to(r)), None)
        return str(path.relative_to(below) if below else path)

    def known(self, connection):
        """{source key: document id} of what was brought in through a connection. A document keeps its id when its file is
        renamed (moved), also to the name of one that was taken out or deleted: the one that is there has the name."""
        mine = [d for d in self.store.list('connector_document', connection['project']) if d['connection_id'] == connection['id']]
        return {d['source_key']: d['id'] for d in sorted(mine, key=lambda d: (d['state'] == 'active', d['state'] != 'removed'))}

    def _item(self, connection, value, known=None):
        """One paper as the app or a pick describes it, checked and in the stored form. known: as known() gives it."""
        if not isinstance(value, dict):
            raise ValueError('CONNECTOR_ITEM_INVALID')
        if set(value) - ITEM_FIELDS:
            raise ValueError('CONNECTOR_ITEM_FIELDS_INVALID')
        row = {k: copy.deepcopy(v) for k, v in value.items() if k in ITEM_FIELDS and k != 'problem'}
        warnings = row['warnings'] = list(row.get('warnings', []))[:20]
        row['title'] = shortened(row.get('title', ''), 1000, warnings).strip()
        if not row['title']:
            raise ValueError('CONNECTOR_TITLE_REQUIRED')
        for field, maximum in [('abstract', 40000), ('doi', 300), ('year', 40), ('citation_key', 200),
                               ('short_title', 300), ('date', 100)]:
            row[field] = shortened(row.get(field, ''), maximum, warnings)
        creators = row.get('creators', [])
        if not isinstance(creators, list) or any(not isinstance(c, dict) or set(c) - CREATOR_FIELDS
                                                 or any(not isinstance(v, str) for v in c.values()) for c in creators):
            raise ValueError('CONNECTOR_CREATORS_INVALID')
        if len(creators) > 100:
            warnings.append('FIELD_SHORTENED')
        row['creators'] = [{k: shortened(v, 500, warnings) for k, v in c.items()} for c in creators[:100]]
        for field, maximum in [('authors', 100), ('tags', 60)]:
            values = row.get(field, [])
            if not isinstance(values, list):
                raise ValueError('CONNECTOR_AUTHORS_INVALID')
            if len(values) > maximum:
                warnings.append('FIELD_SHORTENED')
            row[field] = [shortened(v, 500, warnings) for v in values[:maximum]]
        if connection['provider'] == 'zotero':
            for key in ('item_key', 'attachment_key', 'note_key'):
                if row.get(key) and not re.fullmatch('[A-Z0-9]{8}', row[key]):
                    raise ValueError('ZOTERO_KEY_INVALID')
            row['library_id'] = str(row.get('library_id', '1'))
            row['group_id'] = str(row.get('group_id') or '')
            if not row['library_id'].isdigit() or row['group_id'] and not row['group_id'].isdigit():
                raise ValueError('ZOTERO_LIBRARY_INVALID')
        row['note'] = shortened(row.get('note', ''), MAX_NOTE_CHARS, warnings)
        row['annotations'] = self._annotations(row.get('annotations', []), warnings)
        row['path'], row['file_hash'] = row.get('path') or None, None
        if value.get('problem'):
            raise Blocked(limited(value['problem'], 80))
        if row['path']:
            path = self._readable(connection, row['path'])
            row['path'] = str(path)
            row['file_hash'] = digest(windows_io_path(path).read_bytes())
            if connection['provider'] in {'obsidian', 'folder'}:
                row['source_key'] = self._key(connection, path)
        row['source_key'] = limited(str(row.get('source_key') or row.get('item_key') or digest(row)[:24]), 1000)
        if not row['path'] and not row['note']:
            warnings.append('METADATA_ONLY_ATTACH_PDF_TO_PROCESS')
        row['warnings'] = list(dict.fromkeys(warnings))[:20]
        row['source_id'] = (known or {}).get(row['source_key']) or self._new_id(connection, row['source_key'])
        row['fingerprint'] = digest({k: v for k, v in row.items() if k not in {'warnings', 'fingerprint'} and v not in ('', [], None)})
        previous = self.store.get('connector_document', row['source_id'])
        if previous and previous['fingerprint'] == row['fingerprint'] and previous['state'] == 'active':
            row['change'] = 'unchanged'
        else:
            row['change'] = 'updated' if previous and previous['state'] != 'removed' else 'new'
        return row

    def _new_id(self, connection, key):
        """The id of a document that is brought in for the first time. The one that had this name first may have been renamed (moved)."""
        for n in itertools.count():
            identity = 'src_' + digest([connection['id'], key] + ([n] if n else []))[:28]
            taken = self.store.get('connector_document', identity)
            if not taken or taken['source_key'] == key:
                return identity

    @staticmethod
    def _annotations(values, warnings):
        if not isinstance(values, list):
            raise ValueError('ANNOTATIONS_INVALID')
        if len(values) > MAX_ANNOTATIONS:
            warnings.append('ANNOTATIONS_SHORTENED')
        kept = []
        for annotation in values[:MAX_ANNOTATIONS]:
            if not isinstance(annotation, dict) or set(annotation) - {'id', 'text', 'comment', 'page'}:
                raise ValueError('ANNOTATION_INVALID')
            page = annotation.get('page')
            if page is not None and (type(page) is not int or not 1 <= page <= 50000):
                raise ValueError('ANNOTATION_PAGE_INVALID')
            kept.append({'id': limited(annotation.get('id', ''), 200), 'page': page,
                         **{k: shortened(annotation.get(k, ''), MAX_ANNOTATION_CHARS, warnings) for k in ('text', 'comment')}})
        return kept

    def _readable(self, connection, path):
        try:
            path = self._path(connection, path)
            size = windows_io_path(path).stat().st_size
        except ValueError as error:
            raise Blocked(str(error)) from None
        except OSError:
            raise Blocked('ATTACHMENT_MISSING') from None
        if path.suffix.lower() not in FORMATS:
            raise Blocked('CONNECTOR_FILE_FORMAT_UNSUPPORTED')
        if size > MAX_FILE_BYTES:
            raise Blocked('SOURCE_TOO_LARGE')
        # Memorive's own records (a project's memory folder, opened as a vault or reached through a junction) are no
        # material: an answer would rest on Memorive's earlier answers and knowledge.
        real = Path(os.path.realpath(path))
        if any(real.is_relative_to(folder) for folder in self._own_folders()):
            raise Blocked('SOURCE_IS_MEMORIVE_DATA')
        return path

    def _own_folders(self):
        """The folders of the data folder that hold what Memorive wrote itself (DATA_FILES.md), as their real paths."""
        files = self.store.files
        if files is None:
            return []
        return [Path(os.path.realpath(files.path_for(name))) for name in ('PROJECTS', 'GLOBAL', 'LEDGER')]

    def preview(self, connection_id, paths=None, items=None, bibliography=None, attachment_map=None, confirm_in_app=False):
        """What bringing these papers in would do; nothing is indexed yet. One that cannot be brought in is listed with
        the reason and does not stop the others. confirm_in_app: the window asks whether to bring them in (state)."""
        connection = self.connection(connection_id)
        values, bindings = [], []
        if bibliography:
            path = self._path(connection, bibliography)
            with path.open('rb') as stream:
                data = stream.read(8 * 1024 * 1024 + 1)
            values = parse((path, data))
            bindings.append({'path': str(path), 'hash': digest(data)})
            mappings = attachment_map or {}
            for value in values:
                if value['source_key'] in mappings:
                    value['path'] = mappings[value['source_key']]
        if paths:
            if not isinstance(paths, list):
                raise ValueError('CONNECTOR_PATHS_INVALID')
            for value in paths:
                values.append({'title': Path(str(value)).stem, 'path': str(value),
                               'source_key': self._key(connection, Path(connection['root']) / str(value))})
        if items:
            if not isinstance(items, list):
                raise ValueError('CONNECTOR_ITEMS_INVALID')
            values.extend(items)
        if not 1 <= len(values) <= 2000:
            raise ValueError('CONNECTOR_SELECTION_REQUIRED')
        rows, known = {}, self.known(connection)
        for value in values:
            try:
                row = self._item(connection, value, known)
            except Blocked as blocked:
                key = str(value.get('source_key') or value.get('path') or value['title'])[:1000]
                row = {'source_id': 'blocked_' + digest([connection['id'], key])[:28], 'source_key': key, 'title': value['title'][:1000],
                       'path': str(value.get('path') or '') or None, 'change': 'blocked', 'problem': str(blocked), 'warnings': []}
            rows.setdefault(row['source_id'], row)
        rows = list(rows.values())
        counts = {kind: sum(r['change'] == kind for r in rows) for kind in ('new', 'updated', 'unchanged', 'blocked')}
        with self.store.tx() as db:
            preview = self.store.put('connector_preview', uid('preview_'), connection['project'], {
                'connection_id': connection['id'], 'project': connection['project'], 'connection_revision': connection['revision'],
                'items': rows, 'bindings': bindings, 'created_at': now(), 'preview_hash': digest(rows), 'counts': counts,
                'external_calls': 0}, db=db)
            if confirm_in_app is True:  # a small record: a preview holds whole bibliographies and annotations
                self.store.put('connector_waiting', preview['id'], connection['project'], {
                    'connection_id': connection['id'], 'project': connection['project'], 'counts': counts,
                    'created_at': preview['created_at'], 'state': 'WAITING'}, db=db)
        return preview

    def all_waiting(self):
        with self.store.read() as db:
            ids = [r['id'] for r in db.execute("SELECT id FROM objects WHERE kind='connector_waiting' AND "
                                               "json_extract(body,'$.state')='WAITING' ORDER BY updated DESC,id")]
            return [self.store.get('connector_waiting', i, db=db) for i in ids]

    def waiting(self, preview_id):
        """A preview made in an app that waits for the window's yes."""
        if (self.store.get('connector_waiting', preview_id) or {}).get('state') != 'WAITING':
            raise ValueError('PREVIEW_CONFLICT')
        return self.store.get('connector_preview', preview_id)

    def dismiss(self, preview_id):
        preview = self.waiting(preview_id)
        with self.store.tx() as db:
            self._waited(preview_id, preview['project'], 'DISMISSED', db)
        return {'status': 'DISMISSED'}

    def sent(self):
        rows = [(r, self.store.get('connection', r['connection_id'])) for r in self.all_waiting()]
        return {'waiting': [dict(r, connection_name=c['name'], provider=c['provider'],
                                 project_name=(self.store.get('project', r['project']) or {}).get('name'),
                                 age_seconds=(datetime.now(timezone.utc) - datetime.fromisoformat(r['created_at'])).total_seconds())
                            for r, c in rows if c and c['enabled']]}

    def _waited(self, preview_id, project, state, db):
        row = self.store.get('connector_waiting', preview_id, db=db)
        if row:
            self.store.put('connector_waiting', preview_id, project, dict(row, state=state), db=db)

    def commit(self, preview_id, preview_hash, selected_ids=None):
        preview = self.store.get('connector_preview', preview_id)
        if not preview or preview_hash != preview['preview_hash']:
            raise ValueError('PREVIEW_CONFLICT')
        connection = self.connection(preview['connection_id'])
        if connection['revision'] != preview['connection_revision']:
            raise ValueError('CONNECTION_CHANGED_REPREVIEW')
        offered = {r['source_id'] for r in preview['items'] if r['change'] != 'blocked'}
        selected = set(selected_ids) if selected_ids is not None else offered
        if not selected or selected - offered:
            raise ValueError('PREVIEW_SELECTION_INVALID')
        identity = 'intake_' + digest([preview_id, sorted(selected)])[:28]
        with self.store.tx() as db:
            existing = self.store.get('connector_job', identity, db=db)
            if existing:
                return existing
            for binding in preview['bindings']:  # the bibliography file must be the one previewed
                if digest(self._path(connection, binding['path']).read_bytes()) != binding['hash']:
                    raise ValueError('PREVIEW_SOURCE_CHANGED')
            steps = [{'source_id': r['source_id'], 'status': 'QUEUED', 'attempts': 0} for r in preview['items'] if r['source_id'] in selected]
            self._waited(preview_id, connection['project'], 'DONE', db)
            job = self.store.put('connector_job', identity, connection['project'], {
                'connection_id': connection['id'], 'project': connection['project'], 'preview_id': preview_id,
                'created_at': now(), 'status': 'QUEUED', 'external_calls': 0, 'api_cost': 0, 'currency': 'USD', 'steps': steps}, db=db)
        return self._run(job, connection, preview)

    def _ingest(self, connection, row):
        """Index one paper: its file (when it has one), its bibliography, its annotations and a reading note, each when there
        is any. A part that stayed the same keeps its excerpts, so what cites them still opens."""
        # First, before anything is reused or written: the file must still be the one previewed. The
        # later check in add_library_file is not enough: a paper brought in before returns early, and a
        # file swapped for a PDF without text would only be marked as needing OCR.
        if row['path'] and digest(windows_io_path(self._path(connection, row['path'])).read_bytes()) != row['file_hash']:
            raise ValueError('PREVIEW_SOURCE_CHANGED')
        old = self.store.get('connector_document', row['source_id'])
        if old and old['fingerprint'] == row['fingerprint'] and old['state'] == 'active':
            return old
        # The same PDF in two places is one paper; two notes of the same text (made from one template) are two.
        pdf = bool(row['path']) and row['path'].lower().endswith('.pdf')
        related = next((d for d in self.store.list('connector_document', connection['project'])
                        if pdf and d.get('file_hash') == row['file_hash']), None)
        document_id = (old or related or {}).get('document_id') or uid('doc_')
        described = bool(row['authors'] or row['year'] or row['doi'] or row['abstract'])
        ids, needs_ocr, parts = {}, False, {}
        if row['path']:
            roots = [connection['root'], *connection.get('attachment_roots', [])]
            # COMPATIBILITY (兼容): a file brought in by an earlier version keeps its excerpts' ids, for what cites them
            # (they were named after the paper; see part_shared).
            former = document_id + ':' + connection['id']
            file_id = former if old and library_artifact(connection['project'], former) in old['artifact_ids'] else row['source_id'] + ':file'
            try:
                artifact = self.ws.index.add_library_file(
                    connection['project'], path=row['path'], expected_hash=row['file_hash'], title=row['title'],
                    root=next((r for r in roots if Path(row['path']).is_relative_to(r)), connection['root']), external_id=file_id)
                ids[artifact['id']] = 'note' if not pdf else 'paper' if described else 'document'
            except ValueError as exc:
                if str(exc) != 'SOURCE_REQUIRES_EXISTING_OCR':
                    raise
                needs_ocr = True
        if described or row['tags'] or not (row['path'] or row['note']):
            parts['metadata'] = ('bibliography', self._bibliography(row), {})
        language = freeze(self.ws.language_settings_get())
        if row['annotations']:
            parts['annotations'] = ('annotation', *annotations_text(row, language))
        if row['note']:
            parts['note'] = ('note', row['note'], {})
        names = {'metadata': choose(language, '书目', 'Bibliography', '書誌'), 'annotations': choose(language, '批注', 'Annotations', '注釈'),
                 'note': choose(language, '笔记', 'Note', 'ノート')}
        for part, (material, text, places) in parts.items():
            note = immutable_file(self.store.root / 'connector_sources' / row['source_id'] / (digest([part, text]) + '.md'), text)
            artifact = self.ws.index.add_library_file(
                connection['project'], path=note, root=self.store.root, external_id=row['source_id'] + ':' + part,
                expected_hash=digest(note.read_bytes()), title=row['title'] if part == 'note' else row['title'] + ' · ' + names[part])
            ids[artifact['id']] = material
            if places:
                parts[part] = (material, text, {artifact['id']: places})
        binding = {k: row[k] for k in ('item_key', 'attachment_key', 'note_key', 'group_id', 'library_id', 'version') if row.get(k)}
        inside = row['path'] and Path(row['path']).is_relative_to(connection['root'])
        binding.update(provider=connection['provider'], connection_id=connection['id'], document_id=document_id,
                       source_id=row['source_id'], vault_name=Path(connection.get('root_as_chosen') or connection['root']).name,
                       relative_path=str(Path(row['path']).relative_to(connection['root'])) if inside else None,
                       # What reading an excerpt needs of the document, kept with the material: a lost database gets the
                       # document's row back from it (ArtifactFiles.restored).
                       source_key=row['source_key'], title=row['title'], original_path=row['path'] or None,
                       file_hash=row.get('file_hash'))
        gone = {library_artifact(connection['project'], row['source_id'] + ':' + part)
                for part in ('metadata', 'annotations', 'note') if part not in parts}
        with self.store.tx() as db:
            for identity, material in ids.items():
                kept = self.store.get('artifact', identity, db=db)
                places = next((p[2][identity] for p in parts.values() if identity in p[2]), None)
                kept.pop('annotation_places', None)
                self.store.put('artifact', identity, connection['project'],
                               dict(kept, source_binding=dict(binding, material=material), **({'annotation_places': places} if places else {})), db=db)
            for identity in gone:  # a part it no longer has; an earlier version made an empty one of every file
                kept = self.store.get('artifact', identity, db=db)
                if kept and kept['state'] == 'active':
                    self.store.put('artifact', identity, connection['project'], dict(kept, state='unavailable'), db=db)
            if old and old.get('file_hash') != row['file_hash']:
                self.store.delete('connector_result', row['source_id'], db)
            processing = (old or {}).get('processing') if old and old.get('file_hash') == row['file_hash'] else None
            value = dict(row, connection_id=connection['id'], project=connection['project'], document_id=document_id,
                         state='active', artifact_ids=list(ids), needs_ocr=needs_ocr, processing=processing, updated_at=now())
            if processing and self.processing_bibliography:
                self.processing_bibliography(value)  # its file first, like every file this transaction writes
            return self.store.put('connector_document', row['source_id'], connection['project'], value, db=db)

    @staticmethod
    def _bibliography(row):
        lines = ['# ' + row['title'], '; '.join(row['authors']), row['year'], 'DOI: ' + row['doi'] if row['doi'] else '',
                 row['citation_key'] and '@' + row['citation_key'], ', '.join(row['tags']), row['abstract']]
        return '\n\n'.join(line for line in lines if line) + '\n'

    def _run(self, job, connection, preview):
        """Run the job's steps that are not complete; a step that fails is kept for retry()."""
        started = time.monotonic()
        rows = {r['source_id']: r for r in preview['items']}
        with self.store.tx() as db:
            fresh = self.store.get('connector_job', job['id'], db=db)
            if fresh['status'] == 'RUNNING':
                raise ValueError('CONNECTOR_JOB_BUSY')
            job = self.store.put('connector_job', job['id'], job['project'], dict(
                fresh, status='RUNNING', owner_pid=os.getpid(), owner_identity=process_identity(os.getpid())), db=db)
        for step in job['steps']:
            if step['status'] == 'COMPLETE':
                continue
            step['attempts'] += 1
            step['started_at'] = now()
            try:
                value = self._ingest(connection, rows[step['source_id']])
                step.update(status='COMPLETE', document_id=value['document_id'], error=None)
            except (ValueError, OSError, UnicodeError) as exc:
                step.update(status='ERROR', error=str(exc)[:200])
            job = self.store.put('connector_job', job['id'], job['project'], job)
        errors = sum(s['status'] == 'ERROR' for s in job['steps'])
        job.update(status='PARTIAL' if 0 < errors < len(job['steps']) else ('ERROR' if errors else 'COMPLETE'),
                   elapsed_ms=job.get('elapsed_ms', 0) + round((time.monotonic() - started) * 1000), completed_at=now())
        job = self.store.put('connector_job', job['id'], job['project'], job)
        self.ws.materials_changed(job['project'])
        return job

    def retry(self, job_id):
        job = self.store.get('connector_job', job_id)
        if not job:
            raise ValueError('CONNECTOR_JOB_NOT_FOUND')
        if job['status'] not in {'ERROR', 'PARTIAL', 'INTERRUPTED'}:
            raise ValueError('CONNECTOR_RETRY_STATE_INVALID')
        return self._run(job, self.connection(job['connection_id']), self.store.get('connector_preview', job['preview_id']))

    def refresh(self, connection_id):
        """Look whether the connection's papers changed on disk (while the app was closed) and read those again that did;
        one that is not there any more, or cannot be read again, becomes unavailable."""
        connection = self.connection(connection_id)
        changed, missing = [], []
        for document in self.store.list('connector_document', connection['project']):
            if document['connection_id'] != connection['id'] or not document['path'] or document['state'] == 'removed':
                continue
            try:
                current = digest(windows_io_path(self._path(connection, document['path'])).read_bytes())
            except (OSError, ValueError):
                current = None
            if current != document['file_hash'] or current and document['state'] != 'active':
                if current and self._again(connection, {k: v for k, v in document.items() if k in ITEM_FIELDS})['change'] == 'updated':
                    changed.append(document['id'])
                elif not current:
                    self._mark_unavailable(connection, document, 'unavailable')
                    missing.append(document['id'])
        self.ws.materials_changed(connection['project'])
        return {'status': 'REFRESHED', 'changed': changed, 'missing': missing, 'external_calls': 0}

    def part_shared(self):
        """COMPATIBILITY (兼容): earlier versions gave two files of the same content in one connection one material, which was cited for
        both. Each of them is read again as its own (the desktop does it once when it starts)."""
        with self.store.tx() as db:
            documents = [d for d in self.store.list('connector_document', db=db) if d.get('artifact_ids')]
            of = collections.Counter(i for d in documents for i in d['artifact_ids'])
            shared = [d for d in documents if any(of[i] > 1 for i in d['artifact_ids'])]
            for document in shared:
                note = document['path'] and not document['path'].lower().endswith('.pdf')
                self.store.put('connector_document', document['id'], document['project'], dict(
                    document, artifact_ids=[i for i in document['artifact_ids'] if of[i] == 1],
                    state='changed' if document['state'] == 'active' else document['state'],
                    document_id=uid('doc_') if note else document['document_id']), db=db)
            for identity in [i for i, n in of.items() if n > 1]:
                material = self.store.get('artifact', identity, db=db)
                if material:
                    self.store.put('artifact', identity, material['project'], dict(material, state='unavailable'), db=db)
        for document in shared:
            connection = self.store.get('connection', document['connection_id'])
            if document['state'] == 'active' and connection and connection['enabled']:
                self._again(connection, {k: v for k, v in document.items() if k in ITEM_FIELDS})

    def update(self, connection_id, items=None, paths=None):
        """Read again what the app changed, of what was brought in before: that was agreed to, so it needs no preview.
        What was not brought in is left alone."""
        connection = self.connection(connection_id)
        values = [{'title': Path(str(p)).stem, 'path': str(p), 'source_key': self._key(connection, Path(connection['root']) / str(p))}
                  for p in paths or []] + list(items or [])
        if not 1 <= len(values) <= 2000:
            raise ValueError('CONNECTOR_SELECTION_REQUIRED')
        return {'items': [self._again(connection, value) for value in values]}

    def _again(self, connection, value):
        known = self.known(connection)
        key = value.get('source_key') or ''
        if value.get('path') and connection['provider'] in {'obsidian', 'folder'}:
            key = self._key(connection, Path(connection['root']) / value['path'])
        document = self.store.get('connector_document', known.get(key, ''))
        if not document or document['state'] == 'removed':
            return {'source_key': key, 'change': 'unknown'}
        # The app tells what it knows; what it does not send of a paper stays as it was.
        whole = {**{k: document[k] for k in ITEM_FIELDS if k in document and k not in {'warnings', 'title'}},
                 'title': document['title'], **value}
        if 'title' in value and value['title'] == Path(str(value.get('path') or '')).stem != document['title'] and len(value) <= 3:
            whole['title'] = document['title']  # a path alone names the file, not the paper
        try:
            row = self._item(connection, whole, known)
            change = row['change']
            if change != 'unchanged':
                self._ingest(connection, row)
                change = 'updated'
            return {'source_key': key, 'source_id': document['id'], 'change': change}
        except (ValueError, OSError, UnicodeError) as error:
            # Its text is not what was read before, and cannot be read now (blocked: why; ATTACHMENT_MISSING: the app has
            # it no more). Not 'problem', which _item takes for a paper that cannot come in.
            self._mark_unavailable(connection, document, 'changed', str(error)[:200])
            return {'source_key': key, 'source_id': document['id'], 'change': 'blocked', 'problem': str(error)[:200]}

    def moved(self, connection_id, moves):
        """Files the app renamed or moved: a paper keeps its id, its material and its excerpts, so what cites it still
        opens, in its new place."""
        connection = self.connection(connection_id)
        if not isinstance(moves, list) or len(moves) > 2000:
            raise ValueError('CONNECTOR_PATHS_INVALID')
        done = []
        for move in moves:
            old, new = (str(Path(limited(move[k], 1000))) for k in ('from', 'to'))
            document = self.store.get('connector_document', self.known(connection).get(old, ''))
            if not document or document['state'] == 'removed':
                done.append({'from': old, 'change': 'unknown'})
                continue
            title = Path(new).stem if document['title'] == Path(old).stem else document['title']
            replaced = self.store.get('connector_document', self.known(connection).get(new, ''))
            if replaced and replaced['id'] != document['id'] and replaced['state'] == 'active':
                self._mark_unavailable(connection, replaced, 'unavailable')
            with self.store.tx() as db:
                document = self.store.put('connector_document', document['id'], connection['project'], dict(
                    document, source_key=new, title=title, path=str(Path(connection['root']) / new)), db=db)
            done.append(dict(self._again(connection, {'path': new, 'title': title, 'source_key': new}), **{'from': old}))
        return {'items': done}

    def memory_folder(self, connection_id):
        """The memory folder of the connection's project (projects/[P-…] <name>/, DATA_FILES.md), for the companion to
        open: the same folders the settings page lists (data_folder.py)."""
        connection = self.connection(connection_id)
        state = self.ws.data_folder.state()
        if state.get('reason'):
            return {'path': None, 'reason': state['reason']}
        found = next((p for p in state['projects'] if p['id'] == connection['project']), None)
        if not found or not found['path'] or not Path(found['path']).is_dir():
            return {'path': None, 'reason': 'PROJECT_FOLDER_NOT_FOUND'}
        return {'path': found['path'], 'project_name': found['name']}

    def remove(self, connection_id, source_ids):
        """Take papers out of the project again. Their files in the app stay; what answers cite of them is kept with the
        answers, and bringing a paper in again brings it back."""
        connection = self.connection(connection_id)
        if not isinstance(source_ids, list) or len(source_ids) > 2000:
            raise ValueError('SOURCE_IDS_INVALID')
        for document in [self.document(connection, s) for s in source_ids]:
            self._mark_unavailable(connection, document, 'removed')
        self.ws.materials_changed(connection['project'])
        return {'status': 'REMOVED', 'source_ids': source_ids}

    def _mark_unavailable(self, connection, document, state, blocked=None):
        with self.store.tx() as db:
            self.store.put('connector_document', document['id'], connection['project'],
                           dict(document, state=state, **({'blocked': blocked} if blocked else {})), db=db)
            for identity in document['artifact_ids']:
                material = self.store.get('artifact', identity, db=db)
                if material:
                    self.store.put('artifact', identity, connection['project'], dict(material, state='unavailable'), db=db)

    def results_of(self, document):
        if not document.get('processing'):  # not sent, or its file was replaced since
            return []
        kept = self.store.get('connector_result', document['id'])
        if kept:
            return kept['items']
        whole = document if 'result_items' in document else self.store.get('connector_document', document['id']) or {}
        return whole.get('result_items') or []  # COMPATIBILITY (兼容): they were in the record itself before

    def in_processing(self):
        with self.store.read() as db:
            found = [r['id'] for r in db.execute("SELECT id FROM objects WHERE kind='connector_document' AND "
                                                 "json_extract(body,'$.processing.item_id') IS NOT NULL")]
        return [document for document in (self.store.get('connector_document', identity) for identity in found) if document]

    def observed(self, document, status):
        """Keep what was seen of a document's processing, when it changed. True when it has its first results."""
        if not status:
            return False
        with self.store.tx() as db:
            fresh = self.store.get('connector_document', document['id'], db=db)
            if (not fresh or fresh.get('file_hash') != document.get('file_hash')
                    or fresh.get('processing') != document.get('processing')):
                return False
            cached = self.store.get('connector_result', document['id'], db=db)
            previous = cached['items'] if cached else fresh.get('result_items') or []
            if status['results'] and status['results'] != previous:
                self.store.put('connector_result', document['id'], document['project'], {'items': status['results']}, db=db)
            elif not cached and fresh.get('result_items'):
                self.store.put('connector_result', document['id'], document['project'], {'items': previous}, db=db)
            if status['processing'] != fresh.get('processing') or 'result_items' in fresh:
                fresh.pop('result_items', None)
                self.store.put('connector_document', document['id'], document['project'],
                               dict(fresh, processing=status['processing']), db=db)
        return bool(status['results'] and not previous)

    def document(self, connection, source_id, *, db=None):
        document = self.store.get('connector_document', source_id, db=db)
        if not document or document['connection_id'] != connection['id']:
            raise ValueError('DOCUMENT_SCOPE_MISMATCH')
        return document

    def outputs(self, connection_id, source_id):
        """What Memorive has for a paper: its source note, processing results, knowledge drafts on it.
        The paper's file and the results' files must still be the ones indexed. The answer names no file of this
        computer: the record without the paper's path or the files its bibliography names, the results without theirs."""
        connection = self.connection(connection_id)
        document = self.document(connection, source_id)
        hidden = private_notes.withheld(connection)  # a client may not read the reader's own notes of this connection
        if hidden and document.get('note_key'):
            raise ValueError('DOCUMENT_SCOPE_MISMATCH')
        if document['state'] != 'active':
            raise ValueError('DOCUMENT_SOURCE_CHANGED')
        if document['path'] and digest(self._path(connection, document['path']).read_bytes()) != document['file_hash']:
            raise ValueError('DOCUMENT_SOURCE_CHANGED')
        language = freeze(self.ws.language_settings_get())
        about = [', '.join(document['authors']) + (' (' + document['year'] + ')' if document['year'] else ''),
                 'DOI: [' + document['doi'] + '](https://doi.org/' + document['doi'] + ')' if document['doi'] else '', document['abstract']]
        items = [{'id': 'source-summary', 'title': choose(language, '书目', 'Bibliography', '書誌'), 'kind': 'SOURCE_SUMMARY',
                  'markdown': '\n\n'.join(part for part in about if part.strip()), 'empty': not any(part.strip() for part in about)}]
        if self.processing_status:
            self.observed(document, self.processing_status(document))
            document = self.document(connection, source_id)
        items.extend(dict(i, markdown=connected_notes.readable(i['markdown'], language, i.get('places'), i.get('source_hash')))
                     for i in self.results_of(document))
        job = (document.get('processing') or {}).get('job_id')
        places = job and self.ws.index.files.places
        if not (places and places.offline(job)):
            for item in items:
                if item.get('source_path'):
                    file = Path(item['source_path'])
                    if digest((places.product_now(job, file) if places else file).read_bytes()) != item['source_hash']:
                        raise ValueError('RESULT_SOURCE_CHANGED')
        def refused(ref):  # a draft resting on what of the reader's own notes the client may not see is not given
            material = self.store.get('artifact', ref.get('artifact_id', ''))
            return material and private_notes.refusal(self.store, material)

        for draft in self.store.list('feedback', connection['project']):
            if draft.get('state') in {'retracted', 'RETRACTED'}:
                continue
            parents = draft.get('parents', [])
            if any(ref.get('artifact_id') in document['artifact_ids'] for ref in parents) and not any(map(refused, parents)):
                draft_language = draft.get('language_context') or language
                markdown = (draft.get('claim', '') + '\n\n' + choose(draft_language, '适用范围：', 'Scope: ', '適用範囲：') + draft.get('scope', '')
                            + '\n\n' + choose(draft_language, '局限：', 'Limitations: ', '限界：') + draft.get('limitations', ''))
                taken = draft.get('answer') and self._taken_from(connection, draft['answer'])
                items.append({'id': draft['id'], 'title': draft.get('title', '研究草稿'), 'kind': 'KNOWLEDGE_' + str(draft.get('state', 'DRAFT')),
                              'markdown': markdown, **({'answer': taken} if taken else {})})
        items = [{k: v for k, v in i.items() if k != 'source_path'} | {'markdown': connected_notes.inert(i['markdown'])}
                 for i in items]
        # result_items: results an earlier version kept in the record, with their paths; attachment_suggestions: the
        # files a .bib or .ris named for an entry (BibTeX file, RIS L1), as they are on this computer
        shown = {k: v for k, v in document.items() if k not in {'path', 'result_items', 'attachment_suggestions'}
                 | ({'annotations', 'note'} if hidden else set())}
        return {'document': shown, 'items': items, 'language_context': language}

    def _taken_from(self, connection, answer):
        """The answer a draft was taken from (companion.answer_of), also when the conversation is forgotten since: its sentences
        then (none once it is: thread_forget), none for a client that may not see what of the reader's own notes they cite. None for one not of that form, as after a
        hand edit of the head of the draft's knowledge file: the draft is then shown without it."""
        sentences, cited = (answer.get('sentences', []), answer.get('cited', [])) if isinstance(answer, dict) else (None, None)
        texts = lambda values: isinstance(values, list) and all(isinstance(v, str) for v in values)
        if not (texts(sentences) and texts([answer.get('thread_id'), answer.get('answer_id')]) and type(answer.get('answer_version')) is int
                and isinstance(cited, list) and all(isinstance(e, dict) and isinstance(e.get('id'), str) for e in cited)):
            return None
        hidden = False
        if cited:
            with self.store.read() as db:
                hidden = any(private_notes.excerpt_refusal(self.store, connection['project'], e, db) for e in cited)
        return {'thread_id': answer['thread_id'], 'message_id': answer['answer_id'], 'answer_version': answer['answer_version'],
                'sentences': [] if hidden else [connected_notes.inert(s) for s in sentences]}

    def _body(self, connection, source_id, output_ids):
        result = self.outputs(connection['id'], source_id)
        document = result['document']
        wanted = set(output_ids or ['source-summary'])
        items = [i for i in result['items'] if i['id'] in wanted]
        if not items or wanted - {i['id'] for i in items}:
            raise ValueError('OUTPUT_SELECTION_INVALID')
        language = result['language_context']
        title = connected_notes.inert
        body = '# ' + title(document['title']) + '\n\n' + '\n\n'.join('## ' + title(i['title']) + '\n\n' + i['markdown'] for i in items)
        link = place_in_app({k: document.get(k) for k in ('item_key', 'attachment_key', 'note_key', 'group_id')}
                            | {'provider': connection['provider'] if connection['provider'] == 'zotero' else None}, None, None)
        if link:
            body += '\n\n[' + choose(language, '打开原文', 'Open source', '原文を開く') + '](' + link + ')\n'
        # Text that looks like a block marker must not end the managed block early.
        body = re.sub(r'<!--\s*memo:', '<!-- quoted-memo:', body, flags=re.I)
        return document, body

    def writeback_prepare(self, connection_id, source_id, external_note_id, existing_text='', output_ids=None, format='markdown'):
        """The note text with Memorive's block put in or replaced; the app writes it, then calls
        writeback_ack. A block the user edited or removed is a conflict, not overwritten."""
        connection = self.connection(connection_id)
        if not connection['writeback']:
            raise ValueError('WRITEBACK_DISABLED')
        existing_text = limited(existing_text, MAX_NOTE_CHARS)
        external_note_id = limited(external_note_id, 1000)
        document, body = self._body(connection, source_id, output_ids)
        if format not in {'markdown', 'html'} or (format == 'html' and connection['provider'] != 'zotero'):
            raise ValueError('WRITEBACK_FORMAT_INVALID')
        begin, end = managed_block(source_id)
        identity = 'wb_' + digest([connection['id'], source_id, external_note_id])[:28]
        old = self.store.get('connector_writeback', identity)
        if existing_text.count(begin) != existing_text.count(end) or existing_text.count(begin) > 1:
            raise ValueError('MANAGED_BLOCK_INVALID')
        match = re.search(re.escape(begin) + r'(.*?)' + re.escape(end), existing_text, re.S)
        # A plan already made for this exact note text: the app is retrying the same write.
        existing_hash = digest(existing_text)
        recovered = next((p for p in self.store.list('connector_writeback_plan', connection['project'])
                          if p['writeback_id'] == identity and p['text_hash'] == existing_hash), None)

        def conflict(reason):
            return {'status': 'CONFLICT', 'reason': reason, 'proposed_markdown': body, 'existing_text': existing_text,
                    'suggested_action': 'export_new_note'}

        # COMPATIBILITY (兼容): a Zotero note of version 1 has the markers of a markdown note.
        if match and (not old or digest(match.group(1)) != old['managed_hash']) and not recovered:
            return conflict('USER_EDITED_MANAGED_BLOCK')
        value = {'connection_id': connection['id'], 'project': connection['project'], 'source_id': source_id,
                 'external_note_id': external_note_id, 'writeback_id': identity, 'expected_text_hash': existing_hash,
                 'output_ids': output_ids or ['source-summary'], 'source_fingerprint': document['fingerprint'],
                 'created_at': now(), 'status': 'PREPARED', 'format': format}
        if format == 'html':
            language = freeze(self.ws.language_settings_get())
            mine, parts = connected_notes.to_html(body), connected_notes.split_note(existing_text)
            own = existing_text[:match.start()] + existing_text[match.end():] if match else parts[1] if parts else existing_text
            if parts and not match and (not old or old.get('managed_text') != connected_notes.text_hash(parts[0])) and not recovered:
                return conflict('USER_EDITED_MANAGED_BLOCK')
            if old and not match and not parts:
                return conflict('MANAGED_BLOCK_REMOVED')
            merged = connected_notes.note_html(mine, language, own if connected_notes.plain(own) else '')
            return self.store.put('connector_writeback_plan', uid('wbplan_'), connection['project'], dict(
                value, text=merged, managed_hash='', managed_text=connected_notes.text_hash(mine), text_hash=digest(merged)))
        if old and not match:
            return conflict('MANAGED_BLOCK_REMOVED')
        if connection['provider'] == 'obsidian':  # the plugin writes them into the note's header after the note
            # The record with its path: the note links the paper's file in the vault (outputs gives it without).
            link = self._source_link(connection, self.document(connection, source_id))
            value['properties'] = connected_notes.paper_properties(document, link, value['created_at'])
        block = begin + '\n' + body + '\n' + end
        if match:
            merged = existing_text[:match.start()] + block + existing_text[match.end():]
        else:
            merged = existing_text + ('\n\n' if existing_text else '') + block + '\n'
        return self.store.put('connector_writeback_plan', uid('wbplan_'), connection['project'], dict(
            value, text=merged, managed_hash=digest('\n' + body + '\n'), text_hash=digest(merged)))

    def writeback_ack(self, connection_id, plan_id, text_hash, host_text=None, host_note_id=None):
        """The app wrote a planned note. Zotero may store the HTML note differently (host_text): the
        block in it must still be the planned one."""
        connection = self.connection(connection_id)
        plan = self.store.get('connector_writeback_plan', plan_id)
        if not plan or plan['connection_id'] != connection['id'] or plan['text_hash'] != text_hash:
            raise ValueError('WRITEBACK_RECEIPT_INVALID')
        document = self.document(connection, plan['source_id'])
        self.outputs(connection['id'], document['id'])  # the paper's files must still be the indexed ones
        if document['fingerprint'] != plan['source_fingerprint']:
            raise ValueError('WRITEBACK_SOURCE_CHANGED')
        if host_text is not None:
            if connection['provider'] != 'zotero' or plan.get('format') != 'html' or not re.fullmatch('[A-Z0-9]{8}', host_note_id or ''):
                raise ValueError('WRITEBACK_HOST_INVALID')
            limited(host_text, MAX_NOTE_CHARS)
            parts = connected_notes.split_note(host_text)
            if not parts or connected_notes.text_hash(parts[0]) != plan['managed_text']:
                raise ValueError('WRITEBACK_HOST_NORMALIZATION_CONFLICT')
            plan = dict(plan, external_note_id=host_note_id, writeback_id='wb_' + digest([connection['id'], document['id'], host_note_id])[:28],
                        text_hash=digest(host_text))
        record = {k: v for k, v in dict(plan, status='SYNCED', completed_at=now()).items() if k not in {'text', 'expected_text_hash'}}
        return self.store.put('connector_writeback', plan['writeback_id'], connection['project'], record)

    def answer(self, connection_id, thread_id, message_id, format='markdown'):
        connection = self.connection(connection_id)
        row = answer_versions.project(self.shared_thread(connection, thread_id))
        at = next((i for i, m in enumerate(row['messages']) if m['id'] == message_id and m['role'] == 'assistant'), None)
        if at is None or format not in {'markdown', 'html'}:
            raise ValueError('ANSWER_NOT_FOUND')
        answer, question = row['messages'][at], next((m['text'] for m in reversed(row['messages'][:at]) if m['role'] == 'user'), '')
        language, sources = freeze(self.ws.language_settings_get()), []
        for cited in answer.get('citations') or []:
            place = ('p. ' + str(cited['page']) if cited.get('page') else '')
            link, changed = None, False
            try:
                now_ = self.ws.index.read(cited['id'], connection['project'], expected_hash=cited['content_hash'])
                link = self._link(connection, now_)
            except (ValueError, OSError):
                changed = True
                place += (', ' if place else '') + choose(language, '来源已变化', 'the source has changed', '出典が変更されています')
            sources.append({'title': cited['title'], 'place': place, 'link': link, 'changed': changed})
        text = connected_notes.answer_note(question, answer['text'], sources, language)
        title = ' '.join(question.split())[:120]
        if format == 'html':
            return {'title': title, 'text': '<div data-schema-version="9">' + connected_notes.to_html(text) + '</div>'}
        note = {'title': title, 'text': text}
        if connection['provider'] == 'obsidian':  # the plugin writes them as the new note's properties
            versions = self.ws.saves.history(thread_id, message_id)['versions']
            note['properties'] = connected_notes.answer_properties(thread_id, answer, sources, versions[-1]['number'])
        return note

    @staticmethod
    def _source_link(connection, document):
        """The link to a paper's file as a note of this connection writes it, when the file lies in the same vault."""
        if connection['provider'] != 'obsidian' or document.get('connection_id') != connection['id'] or not document.get('path'):
            return None
        try:
            inside = Path(document['path']).relative_to(connection['root'])
        except ValueError:
            return None
        return '[[' + str(inside).replace('\\', '/')

    @staticmethod
    def _link(connection, evidence):
        """The link to an excerpt as a note of this connection writes it: to a file of the same vault by its name."""
        binding = evidence.get('source_binding') or {}
        if connection['provider'] == 'obsidian' and binding.get('connection_id') == connection['id'] and binding.get('relative_path'):
            path = binding['relative_path'].replace('\\', '/')
            return '[[' + path + ('#page=' + str(evidence['page']) if path.lower().endswith('.pdf') and evidence.get('page') else '')
        return evidence.get('source_uri')

    def open(self, connection_id, evidence_id, expected_hash=None):
        """Where an excerpt is now: the link to it in its app, or its file."""
        connection = self.connection(connection_id)
        found = self.ws.index.read(evidence_id, connection['project'], expected_hash=expected_hash)
        binding = found.get('source_binding') or {}
        mine = binding.get('connection_id') == connection['id']
        return {'title': self._title(found), 'uri': found.get('source_uri'), 'page': found.get('page'), 'text': found['text'],
                'material': found.get('material'), 'annotation': found.get('annotation'), 'content_hash': found['content_hash'],
                'path': binding.get('relative_path') if mine else None, 'link': self._link(connection, found),
                'file': str(self.ws.index.file(found['artifact_id']))}

    def search(self, connection_id, query, limit=8, source_ids=None):
        """Excerpts of the project, or of some papers of it, found on this computer: what the companions say of their search."""
        connection = self.connection(connection_id)
        chosen = self._materials(connection, source_ids) if source_ids else None
        found = self.ws.index.search(query, connection['project'], limit, artifact_ids=chosen, local=True)
        rows = []
        for r in found['results']:
            rows.append({**{k: r.get(k) for k in ('id', 'artifact_id', 'text', 'content_hash', 'material', 'annotation', 'source_uri')},
                         **companion.place(r), 'title': self._title(r),
                         'mine': (r.get('source_binding') or {}).get('connection_id') == connection['id']})
        return {'results': rows}

    def _title(self, evidence):
        """The title of the paper an excerpt is of; that it is an annotation, a note is said apart (material)."""
        document = self.store.get('connector_document', (evidence.get('source_binding') or {}).get('source_id') or '')
        return (document or evidence)['title']

    def _materials(self, connection, source_ids):
        if not isinstance(source_ids, list) or not 1 <= len(source_ids) <= 200:
            raise ValueError('SOURCE_IDS_INVALID')
        documents = [self.document(connection, s) for s in source_ids]
        if any(d['state'] != 'active' for d in documents):
            raise ValueError('DOCUMENT_SOURCE_CHANGED')
        return list(dict.fromkeys(i for d in documents for i in d['artifact_ids']))

    def export(self, connection_id, source_id, output_ids=None):
        """Write a paper's outputs as a new markdown file; the app's own notes are not touched."""
        connection = self.connection(connection_id)
        _document, body = self._body(connection, source_id, output_ids)
        path = self.store.root / 'connector_exports' / connection['id'] / (source_id + '-' + digest(body)[:12] + '.md')
        immutable_file(path, body)
        return {'status': 'EXPORTED', 'path': str(path), 'sha256': digest(body.encode('utf-8')), 'original_notes_modified': False}

    @staticmethod
    def action_id(connection_id, request_id, client_id=None):
        key = [connection_id, request_id]
        if client_id:
            key.append(client_id)
        return 'action_' + digest(key)[:28]

    def queue(self, connection_id, kind, source_id=None, question='', thread_id=None, request_id=None, client_id=None, grant_revision=None,
              source_ids=None, card_ref=None, source_ref=None, *, db=None, confirmation=None):
        """Queue an action for the desktop: ask, agent, process (the PDF), process_retry, or analysis_for_card (a question
        asked of the paper's delivered card: card_ref and source_ref as memo.outputs gives them in the document's
        processing, card_analysis_refs). A question may be about some papers only (source_ids). The same request id gives
        back the same action. A batch supplies its transaction so the actions and its receipt are written together."""
        connection = self.connection(connection_id, db=db)
        if kind not in {'ask', 'agent', 'process', 'process_retry', 'analysis_for_card'}:
            raise ValueError('CONNECTOR_ACTION_INVALID')
        if kind in {'ask', 'agent'} and not limited(question, 8000).strip():
            raise ValueError('QUESTION_INVALID')
        document = self.document(connection, source_id, db=db) if source_id else None
        if kind in {'process', 'process_retry'} and (not document or not document['path']):
            raise ValueError('ATTACHMENT_REQUIRED')
        if kind == 'analysis_for_card':
            card_ref, source_ref = self._asked_of_card(document, question, card_ref, source_ref)
        if thread_id:
            self.shared_thread(connection, thread_id)
        if client_id:
            self.ws.developer.authorize_action(client_id, connection['id'], kind, grant_revision)
        key = limited(request_id or uid('request_'), 120)
        identity = self.action_id(connection['id'], key, client_id)
        payload = {'connection_id': connection['id'], 'project': connection['project'], 'kind': kind, 'source_id': source_id,
                   'question': question, 'thread_id': thread_id}
        if confirmation:
            payload['confirmation'] = confirmation
        if source_ids:
            self._materials(connection, source_ids)
            payload['source_ids'] = list(source_ids)
        if kind == 'analysis_for_card':
            payload.update(card_ref=card_ref, source_ref=source_ref)
        if client_id:
            payload.update(client_id=client_id, grant_revision=grant_revision)
        with (self.store.tx() if db is None else nullcontext(db)) as db:
            old = self.store.get('connector_action', identity, db=db)
            if old:
                if old['request_hash'] != digest(payload):
                    raise ValueError('IDEMPOTENCY_CONFLICT')
                return old
            if client_id:  # an automation client may queue only so many actions
                settings = self.store.get('developer_settings', 'automation', db=db) or {}
                count = sum(1 for a in self.store.list('connector_action', db=db) if a.get('client_id') == client_id and a['status'] in {'QUEUED', 'RUNNING'})
                if count >= settings.get('max_queued', 20):
                    raise ValueError('AUTOMATION_QUEUE_FULL')
            return self.store.put('connector_action', identity, connection['project'],
                                  dict(payload, request_hash=digest(payload), request_id=key, status='QUEUED', created_at=now()), db=db)

    @staticmethod
    def _asked_of_card(document, question, card_ref, source_ref):
        """The card and chunks a question is asked of, checked as far as this side can: the question and the two
        references by the desktop's own rules (documents/workflow/card_analysis.py), and that the card's source is the
        file this connection brought in. The desktop checks them against the card's task when it takes the action."""
        from memorive.documents.workflow.card_analysis import CardAnalysisRefused, question_of, references
        if not document:
            raise ValueError('SOURCE_REQUIRED')
        try:
            question_of(question)
            card, source = references(card_ref, source_ref)
        except CardAnalysisRefused as refused:
            # An agent is told QUESTION_INVALID for a question, as for its other actions; the references keep the
            # desktop's codes.
            code = str(refused)
            raise ValueError('QUESTION_INVALID' if code == 'CARD_ANALYSIS_QUESTION_INVALID' else code) from None
        if card['source_sha256'] != str(document.get('file_hash') or '').upper():
            raise ValueError('CARD_ANALYSIS_SOURCE_MISMATCH')
        return card, source

    def asked_analyses(self):
        """Analyses asked of cards that the desktop took and that have not ended: the desktop follows them."""
        with self.store.read() as db:
            found = [r['id'] for r in db.execute("SELECT id FROM objects WHERE kind='connector_action' AND "
                                                 "json_extract(body,'$.kind')='analysis_for_card' AND "
                                                 "json_extract(body,'$.status')='DISPATCHED'")]
        actions = [self.store.get('connector_action', identity) for identity in found]
        return [a for a in actions if a and (a.get('observation') or {}).get('control_state') not in {'SUCCEEDED', 'FAILED', 'CANCELLED'}]

    def observe_action(self, action_id, observation):
        """Keep what the desktop saw of an action's task (an analysis asked of a card), when it changed, so memo.job_status
        of another process can read it."""
        with self.store.tx() as db:
            fresh = self.store.get('connector_action', action_id, db=db)
            if fresh and fresh.get('observation') != observation:
                self.store.put('connector_action', action_id, fresh['project'], dict(fresh, observation=observation), db=db)

    def shared_thread(self, connection, thread_id):
        """A conversation of the connection's project that may be used outside the window; a temporary one stays in it."""
        thread = self.store.get('thread', thread_id)
        if not thread or thread.get('temporary'):
            raise ValueError('THREAD_NOT_FOUND')
        if thread['project'] != connection['project']:
            raise ValueError('PROJECT_SCOPE_MISMATCH')
        return thread

    def action_retry(self, action_id):
        with self.store.tx() as db:
            action = self.store.get('connector_action', action_id, db=db)
            if not action or action['status'] not in {'ERROR', 'INTERRUPTED'}:
                raise ValueError('CONNECTOR_RETRY_STATE_INVALID')
            self.connection(action['connection_id'], db=db)
            return self.store.put('connector_action', action['id'], action['project'], dict(action, status='QUEUED', error=None, retry_at=now()), db=db)

    def source_changed(self, connection_id, source_ids):
        """The app reports papers it changed; they become unavailable until previewed again."""
        connection = self.connection(connection_id)
        if not isinstance(source_ids, list) or len(source_ids) > 2000:
            raise ValueError('SOURCE_IDS_INVALID')
        documents = [self.document(connection, s) for s in source_ids]
        with self.store.tx() as db:
            for document in documents:
                self.store.put('connector_document', document['id'], connection['project'], dict(document, state='changed'), db=db)
                for identity in document['artifact_ids']:
                    material = self.store.get('artifact', identity, db=db)
                    if material:
                        self.store.put('artifact', identity, connection['project'], dict(material, state='unavailable'), db=db)
        self.ws.materials_changed(connection['project'])
        return {'status': 'CHANGED', 'source_ids': source_ids}

    def pump(self):
        """Desktop background step: say the desktop is online and dispatch queued actions."""
        if time.monotonic() - self.said_online > 3:  # a plugin takes the desktop for closed after 8 seconds
            self.said_online = time.monotonic()
            self.store.put('connector_host', 'desktop', '', {'heartbeat': time.time()})
        waiting = {r['id'] for r in self.all_waiting()}
        if waiting - self.said_waiting and self.on_waiting:
            self.on_waiting()
        self.said_waiting = waiting
        with self.store.read() as db:
            queued = [r['id'] for r in db.execute("SELECT id FROM objects WHERE kind='connector_action' AND "
                                                  "json_extract(body,'$.status')='QUEUED' ORDER BY updated,id")]
        for action in (self.store.get('connector_action', identity) for identity in queued):
            with self.store.tx() as db:
                fresh = self.store.get('connector_action', action['id'], db=db)
                if fresh['status'] != 'QUEUED':
                    continue
                self.store.put('connector_action', action['id'], action['project'], dict(fresh, status='RUNNING'), db=db)
            try:
                result = self._dispatch(action)
                self.store.put('connector_action', action['id'], action['project'], dict(action, status='DISPATCHED', result=result, dispatched_at=now()))
            except (ValueError, OSError, RuntimeError, sqlite3.Error) as exc:
                self.store.put('connector_action', action['id'], action['project'], dict(action, status='ERROR', error=str(exc)[:200]))

    def _dispatch(self, action):
        if action.get('client_id'):
            self.ws.developer.authorize_action(action['client_id'], action['connection_id'], action['kind'], action.get('grant_revision'))
        connection = self.connection(action['connection_id'])
        document = self.document(connection, action['source_id']) if action['source_id'] else None
        if action['kind'] == 'analysis_for_card':
            if not self.analysis_submit:
                raise ValueError('MEMO_DESKTOP_PROCESSOR_REQUIRED')
            if document['state'] != 'active':
                raise ValueError('DOCUMENT_SOURCE_CHANGED')
            return self.analysis_submit(action)
        if action['kind'] in {'ask', 'agent'}:
            asked = action.get('source_ids') or ([document['id']] if document else None)
            materials = self._materials(connection, asked) if asked else None
            # What of the reader's own Zotero notes Memorive may not send to a model for a client stays out (held): a
            # question of the conversation's material, of the whole project too, leaves it out of that; one about some
            # papers is asked of the rest of theirs, and names only the papers that keep any. An earlier answer of the
            # conversation that cites it or was given it is not part of what the model is told (topic.snapshot).
            client = action.get('client_id') and self.ws.developer.client(action['client_id'])
            held = private_notes.unsendable(self.ws, client, connection['project']) if client else set()
            if asked and held:
                asked = [s for s in asked if not (ids := set(self.document(connection, s)['artifact_ids'])) or ids - held]
                materials = [i for i in materials if i not in held]
                if not materials:
                    raise ValueError('DOCUMENT_SCOPE_MISMATCH')
            thread_id, question = action['thread_id'], action['question']
            if thread_id:
                self.shared_thread(connection, thread_id)
            else:
                thread = self.ws.thread_create(connection['project'])
                thread_id = thread['id']
                # The companion's new chat explicitly searches its selected project.
                scope = {'artifact_ids': materials} if materials else {'include_project': True}
                self.ws.attachments.configure(thread_id, thread['revision'], scope)
            if action['kind'] == 'agent':
                if materials:
                    language = freeze(self.ws.language_settings_get())
                    question += '\n\n' + choose(language, '只看这些资料：', 'Only these materials: ', '対象の資料：') + '; '.join(
                        self.document(connection, s)['title'] for s in asked)
                job = self.ws.agent_dispatch(thread_id, question, action['id'], artifact_ids=materials, withheld=held)
            else:
                job = self.ws.ask(thread_id, question, action['id'], artifact_ids=materials, withheld=held)
            return {'thread_id': thread_id, 'job_id': job['id']}
        if not self.processing_submit:
            raise ValueError('MEMO_DESKTOP_PROCESSOR_REQUIRED')
        if action.get('confirmation') and document.get('file_hash') != action['confirmation']['file_hash']:
            raise ValueError('DOCUMENT_SOURCE_CHANGED')
        self.outputs(connection['id'], document['id'])  # the paper's files must still be the indexed ones
        if action['kind'] == 'process_retry':
            if not self.processing_retry:
                raise ValueError('MEMO_DESKTOP_PROCESSOR_REQUIRED')
            result = self.processing_retry(document, action['id'])
        else:
            result = self.processing_submit(document, action['id'])
        if action.get('client_id') and not result.get('project_card') and Path(document['path']).suffix.lower() == '.pdf':
            # A process request for a project PDF includes its delivered card in that project.
            result = dict(result, include_card_in_project=True)
            result.pop('project_card_error', None)
        # Importing the file into the inbox takes time. A newer version can now occupy this source id.
        with self.store.tx() as db:
            fresh = self.store.get('connector_document', document['id'], db=db)
            if fresh and fresh.get('file_hash') == document.get('file_hash') and fresh.get('processing') == document.get('processing'):
                self.store.put('connector_document', fresh['id'], fresh['project'], dict(fresh, processing=result), db=db)
        return result

    def companion(self, method, params):
        return companion.call(self, method, params)

    def desktop(self, method, p):
        methods = {'memo.connections_state': self.state, 'memo.connection_save': self.save, 'memo.connection_preview': self.preview,
                   'memo.connection_commit': self.commit, 'memo.connection_retry': self.retry, 'memo.connection_refresh': self.refresh,
                   'memo.connection_export': self.export, 'memo.connection_queue': self.queue, 'memo.connection_outputs': self.outputs,
                   'memo.connection_action_retry': self.action_retry, 'memo.connections_waiting': self.sent,
                   'memo.connection_waiting': self.waiting,
                   'memo.connection_dismiss': self.dismiss, 'memo.connection_remove': self.remove,
                   'memo.connection_batch_preview': lambda **q: batch_processing.preview(self.ws, **q),
                   'memo.connection_batch_commit': lambda **q: batch_processing.commit(self.ws, **q)}
        return methods[method](**p)
