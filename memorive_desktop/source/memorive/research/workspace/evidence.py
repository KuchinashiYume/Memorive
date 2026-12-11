"""The evidence index: documents cut into excerpts that answers cite by id.
- add_library_file: a library file; the workspace keeps and cites a copy named by its hash
  (library_snapshots/)
- refresh: the files of a project's own folder (its vault), read in place; a file whose size and time of change are as
  when it was read is not read again. What could not be read is listed by a fixed code (REFRESH_FAILURES)
- a PDF's excerpts carry its page and lines on the page; Markdown and text count lines through the
  file, and document processing's <!-- memorive:page:N --> markers give the page
- read() returns an excerpt only while every file it rests on has its recorded hash. Inside
  checking_each_file_once() each file is hashed once; answering gathers in one such block and checks
  again in a new one before saving, so a file changed while the model answered is noticed
- what a client may not see of the reader's own Zotero notes is neither read nor searched (private_notes.py)
material_files.py says where files are and which may be read.
"""
import collections, contextlib, contextvars, math, os, re, time
from pathlib import Path
from urllib.parse import quote
from memorive.research.workspace.material_files import DENY_DIRS,MaterialFiles,connected_path,safe_path
from memorive.research.workspace.private_notes import refusal
from memorive.research.workspace.store import digest,packed,now
from memorive.platform.pdf import open_pdf
from memorive.platform.windows_paths import windows_io_path
from memorive.documents.processing.document_chunk_chunk import PAGE_MARKER

EXTENSIONS={'.md','.txt','.json','.pdf'}
LAYERS={'original','cleaned','card','analysis','unknown'}
PART_MARKER='<!-- memorive:part -->'  # a line of its own in a text of several parts (connections.py)
EXCERPT_CHARS=1800  # an excerpt ends with the first line that brings it to this many characters
# Why refresh could not read a file of the project folder: a password on the PDF, larger than source_bytes takes, a
# PDF without text, in a hidden or app folder, a link or a path that leads out of the folder, not there (or the folder
# itself), or anything else that kept it from being read.
REFRESH_FAILURES=('ENCRYPTED','TOO_LARGE','NEEDS_OCR','HIDDEN_FOLDER','OUTSIDE_FOLDER','NOT_FOUND','UNREADABLE')
_FAILURE_OF={'PDF_PASSWORD_REQUIRED':'ENCRYPTED','SOURCE_TOO_LARGE':'TOO_LARGE','SOURCE_REQUIRES_EXISTING_OCR':'NEEDS_OCR',
             'SOURCE_PRIVATE_DIRECTORY':'HIDDEN_FOLDER','SOURCE_OUTSIDE_VAULT':'OUTSIDE_FOLDER',
             'SOURCE_LINK_REJECTED':'OUTSIDE_FOLDER','SOURCE_ROOT_UNAVAILABLE':'NOT_FOUND'}
# Files hashed in the current checking_each_file_once() block: (path, hash) -> unchanged.
_checked=contextvars.ContextVar('evidence_files_checked',default=None)

def material_layer(artifact):
    layer=artifact.get('material_layer')
    if layer in {'original','cleaned','card','analysis','confirmed_knowledge'}:
        return layer
    if artifact.get('kind')=='preprocessed_full_test':
        return 'original'
    binding=artifact.get('source_binding') or {}
    folder_paper=(artifact.get('kind')=='library' and binding.get('provider')=='folder'
                  and binding.get('material') in {'document','paper'})
    if (folder_paper or artifact.get('kind') in {'source','attachment'}) and Path(artifact.get('path','')).suffix.lower()=='.pdf':
        return 'original'
    if artifact.get('kind')=='derived':
        return 'confirmed_knowledge'
    return 'unknown'

def source_document_hash(artifact):
    """Use recorded lineage, never infer parentage from a title or shared words."""
    value=artifact.get('source_content_hash')
    if not value and material_layer(artifact)=='original' and Path(artifact.get('path','')).suffix.lower()=='.pdf':
        value=artifact.get('content_hash')
    # Earlier library bridge versions encoded the verified source hash here.
    if not value and artifact.get('kind')=='library':
        match=re.fullmatch(r'doc_([a-fA-F0-9]{64})',artifact.get('document_id',''))
        if match:
            value=match.group(1)
    return value.lower() if isinstance(value,str) and re.fullmatch(r'[a-fA-F0-9]{64}',value) else None

def tokens(text):
    words=re.findall(r'[a-z0-9_]{2,}|[㐀-鿿]+',text.lower())
    return [p for w in words for p in ([w] if not re.match('[㐀-鿿]',w) else ([w] if len(w)==1 else [w[i:i+2] for i in range(len(w)-1)]))]

def refresh_failure(error, path, artifact_id=None):
    """A file (or folder) refresh could not read: why (code, of REFRESH_FAILURES), path in the project folder, its
    material (none when it never was one) and the error as raised (detail)."""
    code='NOT_FOUND' if isinstance(error,FileNotFoundError) else _FAILURE_OF.get(str(error),'UNREADABLE')
    return {'code':code,'path':path,'artifact_id':artifact_id,'detail':str(error)[:100]}


def source_bytes(path):
    path_io = windows_io_path(path)
    limit = 24 * 1024 * 1024
    size = path_io.stat().st_size
    if size > limit:
        raise ValueError('SOURCE_TOO_LARGE')
    with path_io.open('rb') as stream:
        raw = stream.read(size + 1)
        if len(raw) > size:
            raw += stream.read(limit + 1 - len(raw))
    if len(raw) > limit:
        raise ValueError('SOURCE_TOO_LARGE')
    return raw


def source_pages(path, raw):
    """(page, text) pairs; a text file is one page without a number."""
    if path.suffix.lower() != '.pdf':
        return [(None, raw.decode('utf-8-sig'))]
    try:
        pages = _pdf_pages(raw)
    except Exception as error:  # the PDF libraries raise errors of their own for a damaged file
        if str(error) == 'PDF_PASSWORD_REQUIRED':
            raise
        raise ValueError('SOURCE_PDF_UNREADABLE') from error
    if not any(text.strip() for _, text in pages):
        raise ValueError('SOURCE_REQUIRES_EXISTING_OCR')
    return pages


def _pdf_pages(raw):
    try:
        with open_pdf(raw) as pdf:
            if pdf.locked:
                raise ValueError('PDF_PASSWORD_REQUIRED')
            return [(page, pdf.text(page)) for page in range(1, pdf.page_count + 1)]
    except ImportError:
        import pypdf, io
        doc = pypdf.PdfReader(io.BytesIO(raw))
        return [(i + 1, page.extract_text() or '') for i, page in enumerate(doc.pages)]


def excerpts_of(identity, project, raw, pages):
    """Excerpts of whole lines, page by page, as rows of the chunks table: (excerpt id, artifact id,
    project, text, first line, last line, page, text hash). In a text file a page marker line ends the
    excerpt, sets the page of the following lines and stays out of the text; so does a part marker line
    (connections.py), after which there is no page.
    """
    document_hash = digest(raw)
    rows = []

    def add(page, taken, first, last):
        content = '\n'.join(taken)
        excerpt_id = 'ev_' + digest([identity, document_hash, page, first, last])[:32]
        rows.append((excerpt_id, identity, project, content, first, last, page, digest(content)))

    for page, text in pages:
        reads_markers = page is None
        lines = text.splitlines()
        taken, size, start = [], 0, 1
        for number, line in enumerate(lines, 1):
            marker = PAGE_MARKER.match(line) if reads_markers else None
            if marker or reads_markers and line == PART_MARKER:
                if taken:
                    add(page, taken, start, number - 1)
                page, taken, size, start = int(marker.group(1)) if marker else None, [], 0, number + 1
                continue
            taken.append(line)
            size += len(line) + 1
            if size >= EXCERPT_CHARS or number == len(lines):
                add(page, taken, start, number)
                taken, size, start = [], 0, number + 1
    return rows


def library_artifact(project, external_id):
    return 'art_' + digest([project, 'library', external_id])[:32]


def annotation_of(artifact, row):
    """The annotation an excerpt of an annotations text holds: its key, the words highlighted and the reader's comment."""
    places = artifact.get('annotation_places')
    if not places:
        return None
    first = max((int(line) for line in places if int(line) <= (row['line_start'] or 0)), default=None)
    return places.get(str(first))


def place_in_app(binding, page, annotation):
    if binding.get('provider') == 'zotero':
        library = 'groups/' + str(binding['group_id']) if binding.get('group_id') else 'library'
        if binding.get('note_key'):
            return 'zotero://select/' + library + '/items/' + binding['note_key']
        if binding.get('attachment_key'):
            where = [k + '=' + str(v) for k, v in (('page', page), ('annotation', (annotation or {}).get('key'))) if v]
            return 'zotero://open-pdf/' + library + '/items/' + binding['attachment_key'] + ('?' + '&'.join(where) if where else '')
        return 'zotero://select/' + library + '/items/' + binding['item_key'] if binding.get('item_key') else None
    if binding.get('provider') == 'obsidian' and binding.get('relative_path'):
        return ('obsidian://open?vault=' + quote(binding['vault_name'], safe='')
                + '&file=' + quote(binding['relative_path'].replace('\\', '/'), safe=''))
    return None


def replace_excerpts(db, identity, rows):
    db.execute('DELETE FROM chunks WHERE artifact_id=?', (identity,))
    db.executemany('INSERT INTO chunks VALUES(?,?,?,?,?,?,?,?)', rows)


@contextlib.contextmanager
def checking_each_file_once():
    # A block inside another checks with the outer one: a build of the card entry index locates many anchors.
    token = _checked.set({} if _checked.get() is None else _checked.get())
    try:
        yield
    finally:
        _checked.reset(token)


def file_unchanged(path, expected_hash):
    checked = _checked.get()
    key = (str(path), expected_hash)
    if checked is not None and key in checked:
        return checked[key]
    unchanged = digest(windows_io_path(path).read_bytes()) == expected_hash
    if checked is not None:
        checked[key] = unchanged
    return unchanged


def page_layout(folder):
    """The page layout (structure bundle) in folder, loaded and verified once per checking block."""
    checked = _checked.get()
    key = ('page layout', str(folder))
    if checked is not None and key in checked:
        return checked[key]
    from memorive.documents.processing.document_structure.bundle import load
    _receipt, structure = load(folder)
    if checked is not None:
        checked[key] = structure
    return structure


class EvidenceIndex:
    def __init__(self,store):
        self.store=store;self.files=MaterialFiles(store);self.rank_model=None;self.vectors=None;self.profile_identity=None
        self.refreshed={}  # project -> the last refresh in this run: at, status, indexed, failures (memo.state)

    def add_library_file(self, project, *, path, root, external_id, expected_hash, title, document_id=None,
                         material_layer='unknown', source_content_hash=None, structure_bundle=None, job_id=None,
                         selection='EXPLICIT_DESKTOP_USER'):
        """Index a file chosen from the library. It must have expected_hash; the workspace keeps a copy
        of it and cites the copy. structure_bundle: the folder of its page layout, if it has one, of job_id's
        products. job_id, the library job whose product the file is, is kept in the material: a project's card
        material finds its card version by it and the card's hash (paper_reading.held). A material added before
        has none until the library adds it again."""
        if not self.store.get('project', project):
            raise ValueError('PROJECT_NOT_FOUND')
        if material_layer not in LAYERS:
            raise ValueError('LIBRARY_MATERIAL_LAYER_INVALID')
        if source_content_hash is not None and (not isinstance(source_content_hash, str)
                                                or not re.fullmatch(r'[a-fA-F0-9]{64}', source_content_hash)):
            raise ValueError('LIBRARY_SOURCE_LINEAGE_INVALID')
        path = safe_path(root, path)
        raw = source_bytes(path)
        raw_hash = digest(raw)
        if raw_hash.lower() != expected_hash.lower():
            raise ValueError('LIBRARY_SOURCE_HASH_MISMATCH')
        structure_binding = None
        if structure_bundle is not None:
            structure_binding = self._page_layout_binding(root, structure_bundle, expected_hash, source_content_hash, job_id)
        snapshot = self._snapshot(raw, raw_hash, path.suffix.lower())
        identity = library_artifact(project, external_id)
        def put_artifact(db, count):
            artifact = {
                'project': project, 'title': title, 'path': str(snapshot), 'root': str(snapshot.parent.resolve()),
                'content_hash': raw_hash, 'state': 'active', 'kind': 'library', 'indexed_at': now(), 'chunks': count,
                'external_id': external_id, 'document_id': document_id or 'doc_' + raw_hash, 'material_layer': material_layer,
                'source_content_hash': source_content_hash.lower() if source_content_hash else None,
                'selection': selection, **({'structure_binding': structure_binding} if structure_binding else {}),
                **({'job_id': job_id} if job_id else {})}
            return self.store.put('artifact', identity, project, artifact, db=db)

        # COMPATIBILITY (兼容): the same text added again keeps the excerpts it was cut into before, unread:
        # saved answers cite them by id,
        # and an earlier version may have cut it otherwise (before page markers were read, or with another PDF
        # library).
        with self.store.tx() as db:
            old = self.store.get('artifact', identity, db=db)
            kept = old and old['content_hash'] == raw_hash and db.execute(
                'SELECT COUNT(*) FROM chunks WHERE artifact_id=?', (identity,)).fetchone()[0]
            if kept:
                return put_artifact(db, kept)
        rows = excerpts_of(identity, project, raw, source_pages(path, raw))
        with self.store.tx() as db:
            row = put_artifact(db, len(rows))
            replace_excerpts(db, identity, rows)
        return row

    def _page_layout_binding(self, root, structure_bundle, expected_hash, source_content_hash, job_id):
        """The page layout must be the one made from this text and its source document."""
        from memorive.documents.processing.document_structure.bundle import load
        folder = safe_path(root, Path(structure_bundle) / 'bundle.json').parent
        _receipt, structure = load(folder)
        if (structure['rawmd_sha256'].lower() != expected_hash.lower()
                or structure['source_sha256'].lower() != str(source_content_hash).lower()):
            raise ValueError('LIBRARY_STRUCTURE_BINDING_MISMATCH')
        return {'path': str(folder), 'root': str(Path(root).resolve()), 'structure_id': structure['structure_id'],
                'source_sha256': structure['source_sha256'], 'rawmd_sha256': structure['rawmd_sha256'],
                **({'job_id': job_id} if job_id else {})}

    def _snapshot(self, raw, raw_hash, suffix):
        """The workspace's copy of a library file, named by its hash; one already on disk must still hold that
        content.
        """
        snapshot = self.files.snapshot(raw_hash, suffix)
        windows_io_path(snapshot.parent).mkdir(exist_ok=True)
        snapshot_io = windows_io_path(snapshot)
        if not snapshot_io.exists():
            import tempfile

            fd, name = tempfile.mkstemp(dir=snapshot_io.parent, suffix='.tmp')
            temporary = Path(name)
            try:
                with os.fdopen(fd, 'wb') as output:
                    output.write(raw)
                try:
                    if os.name == 'nt':
                        os.rename(temporary, snapshot_io)
                    else:
                        os.link(temporary, snapshot_io)
                except FileExistsError:
                    pass
                else:
                    return snapshot
            finally:
                temporary.unlink(missing_ok=True)
        if digest(snapshot_io.read_bytes()) != raw_hash:
            raise ValueError('LIBRARY_SOURCE_HASH_MISMATCH')
        return snapshot

    def refresh(self, project):
        """Reads the project folder's new and changed notes; files gone become unavailable. Settings files and
        private folders are never read; what cannot be read now keeps what was read before and is listed
        under failures (refresh_failure). A file of the same size and time of change as when it was read is not read
        again: a large folder is looked over, not read, each time the window or a change of materials asks for it.
        The result is kept for memo.state (refreshed).
        """
        scope = self.store.get('project', project)
        if not scope:
            raise ValueError('PROJECT_NOT_FOUND')
        if not scope.get('vault'):
            raise ValueError('VAULT_REQUIRED')
        try:
            root = Path(scope['vault']).resolve(strict=True)
        except OSError as error:  # the folder moved, or its drive is out: what was read stays as it was
            return self._refreshed(project, 0, [refresh_failure(error, scope['vault'])])
        failures, indexed, seen, unlisted, changed = [], [], set(), [], False

        def where(path):
            return Path(path).relative_to(root).as_posix() if Path(path).is_relative_to(root) else str(path)

        def not_listed(error):
            folder = Path(error.filename or root)
            unlisted.append(folder)
            failures.append(refresh_failure(error, where(folder)))

        for parent, dirs, files in os.walk(root, followlinks=False, onerror=not_listed):
            # A folder junction is a link as well: what it leads to is not the project's, or is there already.
            dirs[:] = sorted(d for d in dirs if not d.startswith('.') and d not in DENY_DIRS
                             and not Path(parent, d).is_symlink() and not os.path.isjunction(Path(parent, d)))
            for name in sorted(files):
                path = Path(parent, name)
                if path.suffix.lower() not in EXTENSIONS or name.startswith('.'):
                    continue
                # A JSON file is read only when it is a card; others may hold app settings or credentials.
                if path.suffix.lower() == '.json' and not (name.lower().endswith('.card.json') or name.lower() == 'card.json'):
                    continue
                listed, known = where(path), None
                try:
                    path = safe_path(root, path)
                    identity = 'art_' + digest([project, str(path.relative_to(root)).casefold()])[:32]
                    old = self.store.get('artifact', identity)
                    known = identity if old else None
                    stat = windows_io_path(path).stat()
                    # A file changed in the last two seconds may change again within one tick of its clock (two
                    # seconds on a FAT drive) and keep its size: it is read again the next time.
                    recent = time.time_ns() - stat.st_mtime_ns < 2_000_000_000
                    on_disk = {'file_size': stat.st_size, 'file_mtime_ns': None if recent else stat.st_mtime_ns}
                    # As it was when read: read() still checks its hash before an excerpt of it is used.
                    if old and old['state'] == 'active' and not recent and all(old.get(k) == v for k, v in on_disk.items()):
                        seen.add(identity)
                        indexed.append(identity)
                        continue
                    raw = source_bytes(path)
                    raw_hash = digest(raw)
                    if old and old['content_hash'] == raw_hash and old['state'] == 'active':
                        # The same text, touched or copied over: kept, with the size and time of change it has now.
                        self.store.put('artifact', identity, project, dict(old, **on_disk))
                        seen.add(identity)
                        indexed.append(identity)
                        continue
                    rows = excerpts_of(identity, project, raw, source_pages(path, raw))
                    seen.add(identity)
                    artifact = {'project': project, 'title': path.stem, 'path': str(path), 'root': str(root),
                                'content_hash': raw_hash, 'state': 'active', 'kind': 'source', 'indexed_at': now(),
                                'chunks': len(rows), **on_disk}
                    with self.store.tx() as db:
                        self.store.put('artifact', identity, project, artifact, db=db)
                        replace_excerpts(db, identity, rows)
                    indexed.append(identity)
                    changed = True
                except (ValueError, OSError, UnicodeError) as exc:
                    # Held, grown too large, given a password: a material keeps what was read of it before.
                    if known:
                        seen.add(known)
                    failures.append(refresh_failure(exc, listed, known))
        with self.store.tx() as db:
            for item in self.store.list('artifact', project, db=db):
                if (item['kind'] == 'source' and item['state'] == 'active' and item['id'] not in seen
                        and not any(Path(item['path']).is_relative_to(folder) for folder in unlisted)):
                    self.store.put('artifact', item['id'], project, dict(item, state='unavailable'), db=db)
                    changed = True
            # A version or a source gone invalidates query caches and derived knowledge; a look that found nothing
            # changed leaves the project as it was.
            if changed:
                scope = self.store.get('project', project, db=db)
                self.store.put('project', project, project, dict(scope, index_epoch=scope['index_epoch'] + 1), db=db)
        return self._refreshed(project, len(indexed), failures)

    def _refreshed(self, project, indexed, failures):
        """The answer of refresh, kept as the project's last (memo.state, index_refresh)."""
        status = 'PASS' if not failures else 'PARTIAL' if indexed else 'FAILED'
        self.refreshed[project] = {'at': now(), 'status': status, 'indexed': indexed, 'failures': failures}
        return {'status': status, 'indexed': indexed, 'failures': failures, 'project': project}

    def file(self, artifact_id):
        """The file of a material on this computer, for what opens it here: the window and the companions. No answer
        of read() names it, so what an Agent reads of a paper goes through read()."""
        return self.files.path(self.store.get('artifact', artifact_id))

    def read(self, evidence_id, project, *, expected_hash=None, db=None, seen=None):
        """One excerpt with the details of its document, while the files it rests on are unchanged.
        expected_hash: the document version a citation was made from. seen: excerpts already on the
        way here, when a derived note's sources are read."""
        if db is None:
            with self.store.read() as conn:
                return self.read(evidence_id, project, expected_hash=expected_hash, db=conn, seen=seen)
        seen = set() if seen is None else set(seen)
        if evidence_id in seen:
            raise ValueError('EVIDENCE_CYCLE')
        seen.add(evidence_id)
        row = db.execute('SELECT * FROM chunks WHERE id=? AND project=?', (evidence_id, project)).fetchone()
        if not row:
            raise ValueError('EVIDENCE_NOT_FOUND')
        artifact = self.store.get('artifact', row['artifact_id'], db=db)
        refused = refusal(self.store, artifact, db)
        if refused:
            raise ValueError(refused)
        if artifact['state'] != 'active':
            raise ValueError('EVIDENCE_INACTIVE')
        binding = artifact.get('source_binding') or {}
        self._check_files(artifact, binding, project, db, seen)
        if expected_hash and expected_hash != artifact['content_hash']:
            raise ValueError('EVIDENCE_VERSION_CONFLICT')
        annotation = annotation_of(artifact, row)
        uri = place_in_app(binding, row['page'], annotation)
        # A card field shown as its own excerpt must belong to this version of the card.
        field = self.store.get('research_field', evidence_id, db=db)
        if field and (field['content_hash'] != artifact['content_hash'] or field['text_hash'] != row['hash']):
            raise ValueError('EVIDENCE_STALE')
        review = {}
        if artifact['kind'] == 'derived' and artifact.get('feedback_id'):
            proposal = self.store.get('feedback', artifact['feedback_id'], db=db)
            if proposal and proposal.get('artifact_id') == artifact['id']:
                review = {'knowledge_review': {
                    'feedback_id': proposal['id'], 'admission_state': proposal['state'],
                    'human_confirmed': proposal['human_confirmed'], 'revision': proposal['revision'],
                    'notice': 'Current admission metadata. Draft wording inside the saved title or text is historical content. Admission does not establish scientific correctness.'}}
        structure_refs = self._places_in_page_layout(artifact, row['text'])
        # No file of this computer is named (file() gives it to the window): what is read goes through here.
        binding = {k: v for k, v in binding.items() if k != 'original_path'}
        return {'id':evidence_id,'artifact_id':artifact['id'],'title':artifact['title']+(' · '+field['field_label'] if field else ''),'text':row['text'],'card_field':field,
            'content_hash':artifact['content_hash'],'chunk_hash':row['hash'],
            'line_start':row['line_start'],'line_end':row['line_end'],'page':row['page'],'kind':artifact['kind'],'project':project,
            'document_id':binding.get('document_id',artifact.get('document_id',artifact['id'])),'source_uri':uri,'source_binding':binding,
            'material_layer':material_layer(artifact),'source_content_hash':source_document_hash(artifact),**review,
            **({'line_basis':'rawmd_global','source_warnings':artifact['skill_source']['warnings']} if artifact.get('skill_source') else {}),
            **({'structure_refs':structure_refs} if structure_refs else {}),
            **({'material':binding['material']} if binding.get('material') else {}), **({'annotation':annotation} if annotation else {})}

    def _check_files(self, artifact, binding, project, db, seen):
        """Raise unless every file the excerpt rests on still has its recorded hash."""
        if binding:  # it came through a connected app (Zotero, Obsidian ...)
            connection = self.store.get('connection', binding['connection_id'], db=db)
            document = self.store.get('connector_document', binding['source_id'], db=db)
            if not connection or not connection['enabled'] or not document or document['state'] != 'active':
                raise ValueError('EVIDENCE_INACTIVE')
            if document.get('path'):
                original = connected_path(connection, document['path'])
                if not file_unchanged(original, document['file_hash']):
                    raise ValueError('EVIDENCE_STALE')
        path = self.files.document(artifact)
        # A derived note holds only while the excerpts it was made from hold.
        if artifact['kind'] not in {'source', 'library'}:
            for parent in artifact.get('parents', []):
                self.read(parent['id'], project, expected_hash=parent['content_hash'], db=db, seen=seen)
        if not file_unchanged(path, artifact['content_hash']):
            raise ValueError('EVIDENCE_STALE')
        original = self.files.original(artifact)
        if original and not file_unchanged(original, artifact['source_content_hash']):
            raise ValueError('EVIDENCE_STALE')
        extraction = self.files.extraction(artifact)
        if extraction and not file_unchanged(extraction, artifact['extraction_hash']):
            raise ValueError('EVIDENCE_STALE')

    def _places_in_page_layout(self, artifact, text):
        """Where in the page layout this excerpt's text occurs exactly once (at most 16 places)."""
        link = artifact.get('structure_binding')
        if not link:
            return []
        folder = self.files.page_layout(artifact)
        if folder is None:
            return []
        structure = page_layout(folder)
        if structure['structure_id'] != link['structure_id']:
            raise ValueError('EVIDENCE_STRUCTURE_STALE')
        places = []
        for block in structure['blocks']:
            passage = block['text']
            if 12 <= len(passage) <= len(text) and text.count(passage) == 1:
                places.append({'structure_id': structure['structure_id'], 'block_id': block['block_id'],
                               'source_sha256': structure['source_sha256'], 'source_location': block.get('source_location'),
                               'character_start': text.index(passage), 'character_count': len(passage),
                               'status': 'EXACT_RAWMD_TEXT_LOCATION_CANDIDATE'})
                if len(places) == 16:
                    break
        return places

    def unavailable_derived(self,project,artifact_ids=None,*,db=None):
        """Report unusable knowledge without changing its human review state."""
        return self.unavailable(project,artifact_ids,db=db,kinds={'derived'})

    def unavailable(self,project,artifact_ids=None,*,db=None,kinds=None):
        """The active materials (of kinds; None: of every kind) that cannot be read now as they were indexed, with why:
        changed since, or a file that is not there (SOURCE_UNAVAILABLE; SOURCE_ROOT_UNAVAILABLE for a connected folder
        that is not, as on a drive taken away)."""
        if db is None:
            with self.store.tx() as conn:
                return self.unavailable(project,artifact_ids,db=conn,kinds=kinds)
        unavailable={}
        for artifact in self.store.list('artifact',project,db=db):
            if kinds is not None and artifact['kind'] not in kinds or artifact['state']!='active':
                continue
            if artifact_ids is not None and artifact['id'] not in artifact_ids:
                continue
            try:
                first=db.execute('SELECT id FROM chunks WHERE artifact_id=? LIMIT 1',(artifact['id'],)).fetchone()
                if first is None:
                    raise ValueError('EVIDENCE_NOT_FOUND')
                self.read(first['id'],project,expected_hash=artifact['content_hash'],db=db)
            except ValueError as error:
                if str(error) not in {'EVIDENCE_NOT_FOUND','EVIDENCE_INACTIVE','EVIDENCE_STALE','EVIDENCE_VERSION_CONFLICT','SOURCE_ROOT_UNAVAILABLE'}:
                    raise
                unavailable[artifact['id']]={'content_hash':artifact['content_hash'],'reason':str(error)}
            except OSError:
                unavailable[artifact['id']]={'content_hash':artifact['content_hash'],'reason':'SOURCE_UNAVAILABLE'}
        return unavailable

    def search(self,query,project,limit=8,artifact_ids=None,policy_config=None,record=True,words=None,per_document=None,may_send=False,local=False,interests=None):
        from memorive.research.ranking.research_ranking import search
        return search(self,query,project,limit,artifact_ids,policy_config,record,words,per_document,may_send,local,interests)

    # In use, in spite of the name: the claim check, answer coverage and agent hand-offs search with it,
    # by words only and without the ranking policy of search().
    def legacy_lexical_search(self,query,project,limit=8,artifact_ids=None):
        if not isinstance(query,str) or not query.strip() or len(query)>8000:
            raise ValueError('QUERY_INVALID')
        terms=set(tokens(query))
        if not terms:
            return {'results':[],'engine':'local lexical retrieval','stale_excluded':0}
        limit=max(1,min(int(limit),24))
        selected=None if artifact_ids is None else set(artifact_ids)
        with self.store.tx() as db:
            listed=self.store.list('artifact',project,db=db)
            refused={a['id'] for a in listed if refusal(self.store,a,db)}
            chunks=[dict(r) for r in db.execute('SELECT * FROM chunks WHERE project=?',(project,)) if (selected is None or r['artifact_id'] in selected) and r['artifact_id'] not in refused]
            temporary={a['id'] for a in listed if a.get('temporary_thread')}
            chunks=[c for c in chunks if c['artifact_id'] not in temporary or selected is not None and c['artifact_id'] in selected]
            counts=[collections.Counter(tokens(c['text'])) for c in chunks]
            frequency={w:sum(w in c for c in counts) for w in terms}
            n=len(chunks)
            avg=sum(sum(c.values()) for c in counts)/max(n,1)
            scored=[]
            for c,words in zip(chunks,counts):
                length=sum(words.values())
                score=sum(math.log(1+(n-frequency[w]+.5)/(frequency[w]+.5))*words[w]*2.2/(words[w]+1.2*(.25+.75*length/max(avg,1))) for w in terms if words[w])
                if score>0:
                    scored.append((score,c))
            result=[]
            stale=0
            for score,c in sorted(scored,key=lambda x:(-x[0],x[1]['id'])):
                try:
                    ref=self.read(c['id'],project,db=db)
                    ref['score']=round(score*(.7 if ref['kind']=='derived' else 1),5)
                    result.append(ref)
                except (OSError,ValueError):
                    stale+=1
                    continue
                if len(result)>=limit*2:
                    break
        return {'results':sorted(result,key=lambda r:-r['score'])[:limit],'engine':'local lexical retrieval','stale_excluded':stale}
