"""The Zotero highlights, comments and reading notes of a project, as one Agent's client may see them.

A Zotero connection brings a paper's highlights and comments (material 'annotation', an excerpt each) and its reading
notes (a document of its own, with a note_key) in with the paper when the user picks the paper in the connection's
preview: that is what syncs them to this computer (connections.py). They are the reader's own by where they came from:
every material of a reading note (its text, and its title and tags when it has tags), and the highlights and comments of a
paper; a file of the paper is not, whatever it is (a PDF, a saved web page). What a client may do with them is granted
apart, in the client's private_notes,
for one Zotero connection, which is of one project: {connection_id, read, model}. read: the client may read them. model:
Memorive may also send them to a model for it (a question it queues, a search that asks a model); it needs read, and the
client's model permission. A client made before has none, a grant of every project gives none, and another project's
connection is another grant, also for the same PDF. A grant switched off (read false) is kept, so that the client is told
it was withdrawn (PRIVATE_NOTES_REVOKED, state revoked). Without one a client is told nothing of them: no hit, no count,
no excerpt read by an id it kept, no knowledge made from them, no event.

developer_api.py answers a client inside viewing(); the evidence index (read, the word search), the search
(research_ranking.material), connections.outputs and the events ask refusal() or withheld(). The desktop and the
companions view nothing and see everything, as before.

memo.paper_notes (paper_notes) lists and searches them by paper. A paper is a PDF, by the hash of its file, as the
project's papers are (paper_reading.py); a reading note is of the first PDF of its Zotero item. A note's state:
  current   as Zotero last sent it, and its files are the ones read
  edited    its words are not the ones of seen_sha256
  deleted   not in Zotero any more, or taken out of the project
  stale     Zotero changed the paper, or its file changed: Memorive has not read it again yet
  offline   the connection is switched off, or its folder or file cannot be reached now
  revoked   the grant was switched off
"""
import contextlib
import contextvars
from pathlib import Path

from memorive.research.workspace.store import digest

# evidence.py and research_ranking.py import this module: what the listing of notes needs of the workspace's modules
# is imported where it is used.

NOTE_CHARS = 4000  # of a reading note in a list; memo.read_evidence reads the rest by its evidence_ids
_view = contextvars.ContextVar('private_notes_view', default=None)


def connection_of(artifact):
    """The Zotero connection a material of the reader's own came through, else None."""
    binding = artifact.get('source_binding') or {}
    if binding.get('provider') != 'zotero' or not (binding.get('note_key') or binding.get('material') == 'annotation'):
        return None
    return binding['connection_id']


def checked(ws, grants, projects, had=()):
    """A client's private_notes as saved: Zotero connections of its projects, each once; model needs read. A grant the
    client had (had) of a connection removed since or of a project it has no more is dropped, so that giving the project
    back gives none; one given anew there is refused."""
    if not isinstance(grants, list) or len(grants) > 100:
        raise ValueError('CLIENT_PRIVATE_NOTES_INVALID')
    kept, had = {}, {g['connection_id'] for g in had}
    for grant in grants:
        if (not isinstance(grant, dict) or set(grant) != {'connection_id', 'read', 'model'}
                or not isinstance(grant['connection_id'], str) or grant['connection_id'] in kept
                or type(grant['read']) is not bool or type(grant['model']) is not bool or grant['model'] and not grant['read']):
            raise ValueError('CLIENT_PRIVATE_NOTES_INVALID')
        if grant['connection_id'] in had and (ws.store.get('connection', grant['connection_id']) or {}).get('project') not in projects:
            continue
        connection = ws.connections.connection(grant['connection_id'], False)
        if connection['provider'] != 'zotero' or connection['project'] not in projects:
            raise ValueError('CLIENT_CONNECTION_SCOPE_INVALID')
        kept[grant['connection_id']] = grant
    return list(kept.values())


class View:
    """What one client may see of them; sending: what Memorive may send to a model for it."""

    def __init__(self, store, client, sending=False):
        self.store, self.sending, self.known = store, sending, {}
        self.grants = {g['connection_id']: g for g in client.get('private_notes') or []}

    def refusal(self, artifact, db):
        """None when the client may see the material, else the error it is told."""
        if artifact['id'] not in self.known:
            self.known[artifact['id']] = None  # what knowledge rests on is older than it
            self.known[artifact['id']] = self._refusal(artifact, db)
        return self.known[artifact['id']]

    def _refusal(self, artifact, db):
        connection = connection_of(artifact)
        if connection:
            grant = self.grants.get(connection)
            if grant and grant['read'] and (grant['model'] or not self.sending):
                return None
            return 'PRIVATE_NOTES_REVOKED' if grant and not grant['read'] else 'EVIDENCE_NOT_FOUND'
        if artifact.get('kind') != 'derived':
            return None
        # Knowledge holds what it was made from, by material: the excerpts of a note edited since are not there any more.
        for parent in artifact.get('parents') or []:
            row = None if parent.get('artifact_id') else db.execute('SELECT artifact_id FROM chunks WHERE id=?', (parent['id'],)).fetchone()
            identity = parent.get('artifact_id') or row and row['artifact_id']
            source = identity and self.store.get('artifact', identity, db=db)
            if source and self.refusal(source, db):
                return 'EVIDENCE_NOT_FOUND'
        return None

    def readable(self, connection):
        grant = self.grants.get(connection['id'])
        return connection['provider'] == 'zotero' and bool(grant and grant['read'])


@contextlib.contextmanager
def viewing(view):
    token = _view.set(view)
    try:
        yield view
    finally:
        _view.reset(token)


def refusal(store, artifact, db=None):
    """What the client being answered is told of a material it may not see; None when it may, or nobody is viewing."""
    view = _view.get()
    if view is None or not connection_of(artifact) and artifact.get('kind') != 'derived':
        return None
    if db is None:
        with store.read() as conn:
            return view.refusal(artifact, conn)
    return view.refusal(artifact, db)


def excerpt_refusal(store, project, excerpt, db):
    """refusal() of the material of an excerpt as a work record keeps it (id, content_hash, page, line_start, line_end),
    also when the excerpt is not there any more, as after its note was edited: an excerpt's id is made of its material's
    id and of these (evidence.excerpts_of)."""
    view = _view.get()
    if view is None:
        return None
    row = db.execute('SELECT artifact_id FROM chunks WHERE id=?', (excerpt['id'],)).fetchone()
    if row:
        artifact = store.get('artifact', row['artifact_id'], db=db)
        return artifact and view.refusal(artifact, db)
    made = [excerpt.get(k) for k in ('content_hash', 'page', 'line_start', 'line_end')]
    return next((view.refusal(a, db) for a in store.list('artifact', project, db=db)
                 if connection_of(a) and excerpt['id'] == 'ev_' + digest([a['id'], *made])[:32]), None)


def withheld(connection):
    """Whether the client being answered may not read what of the reader's own came through this connection."""
    view = _view.get()
    return view is not None and connection['provider'] == 'zotero' and not view.readable(connection)


def unsendable(ws, client, project, sending=True, db=None):
    """The materials of the project Memorive may not send to a model for this client; sending=False: those it may not
    read, which a folder handed to it leaves out (handoffs.py)."""
    if db is None:
        with ws.store.read() as conn:
            return unsendable(ws, client, project, sending, conn)
    view = View(ws.store, client, sending=sending)
    return {a['id'] for a in ws.store.list('artifact', project, db=db)
            if (connection_of(a) or a.get('kind') == 'derived') and view.refusal(a, db)}


def kept_from_models(ws, client, project):
    """Whether a search for this client must ask no model: it reads notes of the project it may not have sent."""
    for grant in client.get('private_notes') or []:
        connection = ws.store.get('connection', grant['connection_id'])
        if grant['read'] and not grant['model'] and connection and connection['project'] == project:
            return True
    return False


# -- memo.paper_notes --

def paper_notes(ws, client, project, paper_id=None, query=None, note_ref=None, seen_sha256=None, cursor=None, limit=20, *,
                owner):
    """The notes of a paper (paper_id), those that fit a query (best first, at most 24), one note by its note_ref, or all,
    of the connections the client may read, by paper; access says the client's grants of the project's connections."""
    from memorive.research.workspace.paper_reading import _cursor, _read_cursor
    view = View(ws.store, client)
    connections = {c['id']: c for c in ws.store.list('connection', project) if c['provider'] == 'zotero' and c['id'] in view.grants}
    documents = [d for d in ws.store.list('connector_document', project) if d['connection_id'] in connections]
    access = [{'connection_id': i, 'name': c['name'], 'state': 'granted' if view.grants[i]['read'] else 'revoked',
               'model': view.grants[i]['model'], 'online': c['enabled'] and Path(c['root']).is_dir(),
               'synced_at': max((d.get('updated_at') or '' for d in documents if d['connection_id'] == i), default=None) or None}
              for i, c in connections.items()]
    readable = {i: c for i, c in connections.items() if view.readable(c)}
    papers = _papers(ws, project, [d for d in documents if d['connection_id'] in readable])
    if note_ref is not None:
        return {'access': access, 'note': _one(ws, project, view, connections, papers, note_ref, seen_sha256)}
    if not readable:
        return {'access': access, 'papers': [], 'next_cursor': None, 'gaps': ['not_granted']}
    notes = [n for d, paper in papers.values() for n in _notes(ws, project, d, readable[d['connection_id']], paper)
             if paper_id is None or n['paper']['paper_id'] == paper_id]
    if query is not None:
        found = _found(ws, project, query, {n['note_ref']: n for n in notes})
        return {'access': access, 'papers': _by_paper(found), 'next_cursor': None, 'gaps': [] if found else ['no_shared_terms']}
    offset = 0
    if cursor is not None:
        at = _read_cursor(cursor)
        if at[:4] != [owner, project, paper_id or '', 'paper_notes']:
            raise ValueError('CURSOR_INVALID')
        offset = at[4]
    notes.sort(key=lambda n: (n['paper']['title'].casefold(), n['page'] or 0, n['note_ref']))
    more = offset + limit < len(notes)
    return {'access': access, 'papers': _by_paper(notes[offset:offset + limit]), 'gaps': [],
            'next_cursor': _cursor([owner, project, paper_id or '', 'paper_notes', offset + limit]) if more else None}


def _papers(ws, project, documents):
    """{document id: (document, the paper it is of)} of the documents that hold notes."""
    from memorive.documents.library.product_controller import paper_row_id
    held = set(ws.paper_reading.papers(project))
    files = {}
    for d in sorted(ws.store.list('connector_document', project), key=lambda d: d['source_key']):
        if d.get('file_hash') and d.get('item_key'):
            files.setdefault((d['connection_id'], d.get('group_id'), d['item_key']), d)
    found = {}
    for d in documents:
        if d['state'] == 'removed' or not (d.get('note_key') or d.get('annotations')):
            continue
        pdf = d if d.get('file_hash') else files.get((d['connection_id'], d.get('group_id'), d.get('item_key')))
        source = pdf['file_hash'].upper() if pdf else None
        found[d['id']] = (d, {'paper_id': paper_row_id(source) if source else None, 'source_sha256': source,
                              'title': (pdf or d)['title'], 'in_project_papers': source in held})
    return found


def _state(ws, project, document, connection):
    """The state of what a document holds of the reader's own, as the module's docstring says (edited is a note's)."""
    from memorive.research.workspace import evidence
    if not connection['enabled']:
        return 'offline'
    if document['state'] != 'active':
        if document['state'] == 'removed' or document.get('blocked') == 'ATTACHMENT_MISSING':
            return 'deleted'
        return 'offline' if document['state'] == 'unavailable' else 'stale'
    with ws.store.read() as db:
        first = db.execute('SELECT id FROM chunks WHERE artifact_id IN (?, ?) LIMIT 1',
                           [evidence.library_artifact(project, document['id'] + part) for part in (':annotations', ':note')]).fetchone()
    if first is None:
        return 'stale'
    try:
        ws.index.read(first['id'], project)
    except OSError:
        return 'offline'
    except ValueError as error:
        return 'offline' if str(error) == 'SOURCE_ROOT_UNAVAILABLE' else 'stale'
    return 'current'


def _notes(ws, project, document, connection, paper):
    """The highlights and comments, or the reading note, of a document, as memo.paper_notes gives them."""
    from memorive.research.workspace import evidence
    state = _state(ws, project, document, connection)
    if state == 'deleted':
        return []
    binding = {k: document.get(k) for k in ('item_key', 'attachment_key', 'note_key', 'group_id')} | {'provider': 'zotero'}
    with ws.store.read() as db:
        def excerpts(part, line=None):
            artifact = evidence.library_artifact(project, document['id'] + part)
            rows = db.execute('SELECT id, line_start FROM chunks WHERE artifact_id=? ORDER BY line_start', (artifact,)).fetchall()
            material = ws.store.get('artifact', artifact, db=db) if rows and state == 'current' else None
            ids = [r['id'] for r in rows if line is None or r['line_start'] == line] if material else []
            return {'evidence_ids': ids, 'content_hash': material['content_hash']} if ids else {}
        common = {'state': state, 'paper': paper, 'synced_at': document.get('updated_at')}
        if document.get('note_key'):
            note = document['note']
            return [{'note_ref': document['id'] + '#note', 'kind': 'note', 'text': note[:NOTE_CHARS], 'page': None,
                     **({'truncated': True} if len(note) > NOTE_CHARS else {}), 'sha256': digest(note),
                     'open': evidence.place_in_app(binding, None, None), **excerpts(':note'), **common}]
        material = ws.store.get('artifact', evidence.library_artifact(project, document['id'] + ':annotations'), db=db) or {}
        lines = {place['key']: int(line) for line, place in (material.get('annotation_places') or {}).items()}
        return [{'note_ref': document['id'] + '#' + a['id'], 'kind': 'annotation', 'highlight': a['text'], 'comment': a['comment'],
                 'page': a['page'], 'sha256': digest([a['text'], a['comment']]),
                 'open': evidence.place_in_app(binding, a['page'], {'key': a['id']}),
                 **(excerpts(':annotations', lines[a['id']]) if a['id'] in lines else {}), **common}
                for a in document['annotations'] if a['text'].strip() or a['comment'].strip()]


def _one(ws, project, view, connections, papers, note_ref, seen):
    """One note by its note_ref, with its state; a note of a connection the client has no grant of is not found."""
    document = ws.store.get('connector_document', note_ref.partition('#')[0])
    if not document or document['project'] != project or document['connection_id'] not in connections:
        raise ValueError('PRIVATE_NOTE_NOT_FOUND')
    connection = connections[document['connection_id']]
    if not view.readable(connection):
        return {'note_ref': note_ref, 'state': 'revoked'}
    paper = papers[document['id']][1] if document['id'] in papers else None
    note = next((n for n in _notes(ws, project, document, connection, paper) if n['note_ref'] == note_ref), None) if paper else None
    if note is None:
        return {'note_ref': note_ref, 'state': 'deleted', 'paper': paper}
    if seen is not None and seen != note['sha256'] and note['state'] != 'offline':
        note['state'] = 'edited'
    return note


def _found(ws, project, query, notes):
    """The notes whose words fit the query, best first: the evidence index's search by words, of their materials only
    (no model, no vectors). hit: what of a note the words are in (highlight, comment, note, or the paper's title)."""
    from memorive.research.ranking.word_search import words
    from memorive.research.workspace import evidence
    def material(ref):
        source, _, key = ref.partition('#')
        return evidence.library_artifact(project, source + (':note' if key == 'note' else ':annotations'))

    materials = sorted({material(ref) for ref, n in notes.items() if n.get('evidence_ids')})
    if not materials:
        return []
    config = dict(ws.weights.settings(project)['config'], embedding_profile_ref=None)
    rows = ws.index.search(query, project, limit=24, artifact_ids=materials, policy_config=config, record=False, local=True)['results']
    asked, found = set(words(query)), {}
    for row in rows:  # best first: the first excerpt of a reading note is the one it is found by
        annotation = row.get('annotation')
        ref = (row.get('source_binding') or {}).get('source_id', '') + '#' + (annotation['key'] if annotation else 'note')
        note = notes.get(ref)
        if note is None or ref in found:
            continue
        if annotation:
            said = [('highlight', annotation['highlight']), ('comment', annotation['comment'])]
        else:
            said = [('note', row['text'])]
            note = dict(note, text=row['text'], evidence_ids=[row['id']])
        found[ref] = dict(note, hit=[part for part, text in said if asked & set(words(text))] or ['title'])
    return list(found.values())


def _by_paper(notes):
    papers = {}
    for note in notes:
        paper = note['paper']
        papers.setdefault(paper['paper_id'] or note['note_ref'], dict(paper, notes=[]))['notes'].append(
            {k: v for k, v in note.items() if k != 'paper'})
    return list(papers.values())


def counts(ws, client, project):
    """{paper id: how many notes the client may read} of the papers with any (None: of Zotero items without a PDF)."""
    view = View(ws.store, client)
    readable = {c['id']: c for c in ws.store.list('connection', project) if view.readable(c)}
    if not readable:
        return {}
    found = {}
    documents = [d for d in ws.store.list('connector_document', project) if d['connection_id'] in readable and d['state'] == 'active']
    for document, paper in _papers(ws, project, documents).values():
        n = 1 if document.get('note_key') else sum(1 for a in document['annotations'] if a['text'].strip() or a['comment'].strip())
        found[paper['paper_id']] = found.get(paper['paper_id'], 0) + n
    return found
