"""Card drafts an Agent hands back (memo.card_draft_submit): the card it made of a paper of a project, with the
material it read the paper in (each material with the hash it read it at), what it checked (pages, sections, a note)
and, for each part of the card, the paper's own words it rests on. The desktop checks the draft against the paper's
text and, when every part has its place there, admits it as a version of the paper's card
(documents/library/agent_cards.py). The Agent's client needs the draft permission, as for a knowledge draft
(memo.submit_draft, which stays as it is); developer_api.py checks the client and the project.

One receipt per request: the same client and request_id give back the same receipt, and the same request_id with
other content is IDEMPOTENCY_CONFLICT. A client has at most PENDING drafts waiting. A receipt's state:
- RECEIVED: waiting for the desktop, which checks drafts in pump() (desktop_connections.py, each second);
- LEAD: kept as a lead and not admitted, with its gaps, each saying where in the draft: only a summary, no material
  or checked range named, a material that is not the paper's text, a quote the paper does not hold, a number not in
  its own quote, a part of the card with no place in the paper;
- RECHECK: returned to be checked again: a material it was read in is no longer the project's as it was read
  (changed or removed);
- ADMITTED: a version of the paper's card (card_version_id, revision), admitted unchecked: every field and number is
  unknown until a card check runs, whatever the Agent wrote in said (kept as written, never read here). The
  version is not the paper's current card; a person adopts it in the library's review (paper_review.py), which is
  recorded apart from the admission: it becomes the paper's current card and goes into the draft's project as the
  paper's card material (adopted; the receipt's adopted_at);
- FAILED: the desktop could not check or admit it (error says why), such as when the paper's text cannot be read now
  or the card's admission was refused.
Nothing here calls a model (model_calls 0): a model check of a card is a card task a person starts.
The receipts are kept in records/card_draft.jsonl of their project (file_kinds.py); the files of an admission in
card_drafts/<draft id>/ of the workspace folder.
"""
import re
from datetime import datetime

from memorive.documents.card_distillation.card import CONTENT_FIELDS
from memorive.documents.library.product_controller import paper_row_id
from memorive.research.workspace.evidence import material_layer, source_document_hash
from memorive.research.workspace.store import digest, now

METHODS = frozenset({'memo.card_draft_submit', 'memo.card_draft_status'})  # an Agent's, permission draft
DESKTOP = frozenset({'memo.card_drafts'})
READ_ONLY = frozenset({'memo.card_draft_status'})
KIND = 'card_draft'
SCHEMA = 'MemoCardDraft-v1'
PENDING = 20
# Matches the partial index in store.py. Finished drafts can contain the whole card and its sources.
WAITING = "FROM objects WHERE kind='card_draft' AND json_extract(body,'$.state')='RECEIVED'"
TEXT_LAYERS = ('original', 'cleaned')
REQUEST_ID = re.compile(r'[\w-]{8,96}')


def _object(properties, required=()):
    return {'type': 'object', 'properties': properties, 'required': list(required), 'additionalProperties': False}


def _list(items, most):
    return {'type': 'array', 'items': items, 'maxItems': most}


TEXT = {'type': 'string', 'minLength': 1, 'maxLength': 16000}
SHORT = {'type': 'string', 'maxLength': 2000}
QUOTE = {'type': 'string', 'minLength': 1, 'maxLength': 4000}
PAGE = {'type': 'integer', 'minimum': 0}
WHERE = {'quote': {**QUOTE, 'description': "The paper's own words, copied as written."},
         'page': {**PAGE, 'description': 'The page the words are on, if known.'}}
ANCHOR = _object(WHERE, ['quote'])
FIELD = _object({
    'value': {'anyOf': [{'type': 'string', 'maxLength': 8000}, _list({'type': 'string', 'maxLength': 4000}, 50)],
              'description': 'Text; a list of items for research_object, method and boundary_conditions.'},
    'anchors': _list(_object({**WHERE, 'items': {**_list({'type': 'integer', 'minimum': 0}, 50),
                                                 'description': 'For a list: the items (from 0) these words support.'}},
                             ['quote']), 50)}, ['value'])
NUMBER = _object({'value': {'type': 'string', 'minLength': 1, 'maxLength': 200}, 'unit': SHORT, 'metric': SHORT,
                  'sample': SHORT, 'stat': SHORT, **WHERE}, ['value', 'metric', 'quote'])
COMPARISON = _object({'object': SHORT, 'condition': SHORT, 'groups': _list(SHORT, 50), 'scale': SHORT, 'time': SHORT,
                      'scenario': SHORT, 'applicability': SHORT, 'anchors': _list(ANCHOR, 20)}, ['object', 'groups'])
CARD = _object({'title': SHORT, 'fields': _object({name: FIELD for name in CONTENT_FIELDS}),
                'key_data': _list(NUMBER, 300), 'comparisons': _list(COMPARISON, 100),
                'limitations': _list(ANCHOR, 100), 'outlook': _list(ANCHOR, 100)})
SCHEMAS = {
    'memo.card_draft_submit': _object({
        'project': TEXT, 'paper_id': TEXT,
        'request_id': {**TEXT, 'description': 'Your own id of this draft, 8 to 96 letters, digits, _ or -; sending it '
                                              'again gives back the same receipt.'},
        'card_version_id': {**TEXT, 'description': 'The card version you started from, if any.'},
        'read': {**_list(_object({'material_id': TEXT, 'content_hash': TEXT}, ['material_id', 'content_hash']), 24),
                 'description': "The project's materials of the paper's text you read: read_scope materials and "
                                'content_hash as the reading tools gave them.'},
        'checked': _object({'pages': _list(PAGE, 2000), 'sections': _list(SHORT, 200), 'note': SHORT}),
        'card': CARD, 'summary': {'type': 'string', 'minLength': 1, 'maxLength': 20000},
        'said': {**SHORT, 'description': 'What you say you checked. Kept as written; Memorive does its own check.'}},
        ['project', 'paper_id', 'request_id']),
    'memo.card_draft_status': _object({'project': TEXT, 'draft_id': TEXT}, ['project', 'draft_id'])}
DESCRIPTIONS = {
    'memo.card_draft_submit': "Hand back a card you made of a paper of a project, with the paper's own words for each "
                              'part, the materials you read it in and what you checked. Memorive checks the words in the '
                              'paper and admits the card as a new card version, unchecked, for the user to adopt; a '
                              'draft with gaps is kept as a lead. The same request_id gives back the same receipt.',
    'memo.card_draft_status': 'The receipt of a card draft you handed back: its state, its gaps and the card version '
                              'it became.'}


class CardDrafts:
    def __init__(self, workspace):
        self.ws = workspace
        self.store = workspace.store

    # -- an Agent's calls --

    def agent(self, method, p, *, client):
        if method == 'memo.card_draft_status':
            draft = self.store.get(KIND, p['draft_id'])
            if not draft or draft['project'] != p['project'] or draft['client_id'] != client['id']:
                raise ValueError('CARD_DRAFT_NOT_FOUND')
            return receipt(draft)
        return self.submit(p, client=client)

    def submit(self, p, *, client):
        if not REQUEST_ID.fullmatch(p['request_id']):
            raise ValueError('REQUEST_ID_INVALID')
        if not p.get('card') and not p.get('summary'):
            raise ValueError('CARD_DRAFT_EMPTY')
        source = self.paper(p['project'], p['paper_id'])
        given = {key: p.get(key) for key in ('project', 'paper_id', 'card_version_id', 'read', 'checked', 'card',
                                             'summary', 'said')}
        identity = 'card_draft_' + digest([client['id'], p['request_id']])[:28]
        with self.store.tx() as db:
            old = self.store.get(KIND, identity, db=db)
            if old:
                if old['request_hash'] != digest(given):
                    raise ValueError('IDEMPOTENCY_CONFLICT')
                return receipt(old)
            waiting = db.execute("SELECT count(*) " + WAITING + " AND json_extract(body,'$.client_id')=?",
                                 (client['id'],)).fetchone()[0]
            if waiting >= PENDING:
                raise ValueError('CARD_DRAFTS_WAITING_FULL')
            draft = self.store.put(KIND, identity, p['project'], {
                **given, 'schema_version': SCHEMA, 'source_sha256': source, 'client_id': client['id'],
                'made_by': 'agent:' + (client.get('agent') or 'unnamed'), 'request_id': p['request_id'],
                'request_hash': digest(given), 'state': 'RECEIVED', 'gaps': [], 'model_calls': 0,
                'received_at': now()}, db=db)
        return receipt(draft)

    def paper(self, project, paper_id):
        """The source hash of a paper the project holds."""
        for source in self.ws.paper_reading.papers(project):
            if paper_row_id(source) == paper_id:
                return source
        raise ValueError('PAPER_NOT_FOUND')

    # -- the desktop --

    def desktop(self, method, p):
        """memo.card_drafts: the drafts of a project, of one paper (paper_id, its library row: the library's review
        lists them from every project), or of both; newest first, each with what it holds and its project's name."""
        drafts = [dict(d, project_name=(self.store.get('project', d['project']) or {}).get('name'))
                  for d in self.store.list(KIND, p.get('project'))
                  if not p.get('paper_id') or d['paper_id'] == p['paper_id']]
        return {'drafts': sorted(drafts, key=lambda d: d['received_at'], reverse=True)}

    def pump(self, library):
        """Checks the drafts that wait, with the library of the desktop (desktop_connections.py)."""
        from memorive.documents.card_distillation.errors import EvidenceExtractionError
        from memorive.documents.card_review.errors import EvidenceReviewError
        from memorive.documents.card_states.errors import KnowledgeAdmissionError
        from memorive.documents.library.card_versions import CardVersionDamaged
        with self.store.read() as db:
            ids = db.execute("SELECT id " + WAITING + " ORDER BY updated DESC,id")
            drafts = [self.store.get(KIND, row['id'], db=db) for row in ids]
        for draft in drafts:
            try:
                found = self.check(draft, library)
            # Kept on the draft, which is not tried again each second, and the desktop's loop goes on with the next
            # one. A library error is a ValueError (LibraryProductError); a refused admission is a RuntimeError
            # (CardAdmissionError) or an error of the card state machine (KnowledgeAdmissionError, such as a card
            # with no paper_id or an admission log that cannot be written); a card or chunks the review cannot read
            # is an EvidenceReviewError.
            except (ValueError, OSError, RuntimeError, CardVersionDamaged, EvidenceExtractionError,
                    KnowledgeAdmissionError, EvidenceReviewError) as error:
                found = {'state': 'FAILED',
                         'error': (getattr(error, 'code', None) or str(error) or type(error).__name__)[:200]}
            self.store.put(KIND, draft['id'], draft['project'], {**draft, **found, 'checked_at': now()})

    def check(self, draft, library):
        """What becomes of a draft: {state, gaps?, admission?}."""
        from memorive.documents.library import agent_cards
        if not draft.get('card'):
            return {'state': 'LEAD', 'gaps': [{'code': 'summary_only', 'at': '/summary'}]}
        # A checked range names a page, a section or a note; one with all of them empty names nothing.
        checked = draft.get('checked') or {}
        named = {'read': bool(draft.get('read')), 'checked': bool(checked.get('pages') or checked.get('sections')
                                                                  or str(checked.get('note') or '').strip())}
        gaps = [{'code': code, 'at': '/' + key} for key, code in (('read', 'material_missing'),
                                                                   ('checked', 'checked_missing')) if not named[key]]
        if gaps:
            return {'state': 'LEAD', 'gaps': gaps}
        texts, returned = [], []
        for i, read in enumerate(draft['read']):
            material = self.store.get('artifact', read['material_id'])
            if (not material or material['project'] != draft['project']
                    or str(source_document_hash(material) or '').upper() != draft['source_sha256']
                    or material_layer(material) not in TEXT_LAYERS):
                gaps.append({'code': 'not_the_paper_text', 'at': f'/read/{i}'})
            elif material['state'] != 'active' or material['content_hash'] != read['content_hash']:
                returned.append({'code': 'material_changed', 'at': f'/read/{i}'})
            else:
                texts.append(material)
        if returned:
            return {'state': 'RECHECK', 'gaps': returned + gaps}
        if gaps:
            return {'state': 'LEAD', 'gaps': gaps}
        job = next((m['job_id'] for m in texts if m.get('job_id')), None)
        if job is None:
            raise ValueError('CARD_DRAFT_TEXT_WITHOUT_TASK')
        rows, raw = agent_cards.chunks_of(library, job)
        at = datetime.fromisoformat(draft['received_at']).astimezone().isoformat(timespec='minutes')
        try:
            # A card without a title of its own is named after the paper: the text's title before ' · ', as the
            # library names a paper after its files (product_controller.py).
            fm = agent_cards.build(draft['card'], rows, made_by=draft['made_by'], at=at,
                                   title=draft['card'].get('title') or texts[0]['title'].split(' · ', 1)[0].strip())
        except agent_cards.DraftGaps as found:
            return {'state': 'LEAD', 'gaps': found.gaps}
        paper = library.card_versions.list_versions(draft['source_sha256']) or {}
        listed = {v['card_version_id'] for v in paper.get('versions') or []}
        started = str(draft.get('card_version_id') or '').lower()
        parent = started if started in listed else (paper.get('current') or {}).get('card_version_id')
        admission = agent_cards.admit(library, draft_id=draft['id'], source_sha256=draft['source_sha256'],
                                      chunks_job=job, rows=rows, raw=raw, fm=fm, parent=parent,
                                      stage_root=self.store.root / 'card_drafts')
        return {'state': 'ADMITTED', 'gaps': [], 'admission': admission}

    def adopted(self, record, versions):
        """A version made from a draft of this workspace that a person adopted (record, the library's version
        record): its card, copied as the version keeps it, becomes a card material of the draft's project with the
        draft as its task, so the project holds the version (paper_reading.held); {project, material_id}. None for a
        version of no draft here."""
        draft = self.store.get(KIND, str(record['card_ref']['job_id']))
        if not draft or (draft.get('admission') or {}).get('card_version_id') != record['card_version_id']:
            return None
        source = draft['source_sha256']
        row = self.ws.index.add_library_file(
            draft['project'], path=versions.card_file(source, record['card_version_id']), root=versions.root,
            external_id='card_version:' + record['card_version_id'], expected_hash=record['card_ref']['sha256'],
            title=record.get('title') or draft['paper_id'], document_id='doc_' + source,
            source_content_hash=source, material_layer='card', job_id=draft['id'])
        from memorive.research.workspace.card_entry_index import CardEntryIndex, built
        built(CardEntryIndex(self.ws), draft['project'], 'card_draft_adopted')
        self.store.put(KIND, draft['id'], draft['project'],
                       {**draft, 'adopted_at': draft.get('adopted_at') or now(), 'material_id': row['id']})
        return {'project': draft['project'], 'material_id': row['id']}


def receipt(draft):
    """A draft as its Agent is told it."""
    said = {'draft_id': draft['id'], **{k: draft.get(k) for k in ('state', 'project', 'paper_id', 'request_id',
                                                                    'received_at', 'checked_at', 'gaps', 'model_calls')}}
    admission = draft.get('admission')
    if admission:
        said.update(card_version_id=admission['card_version_id'], revision=admission['revision'],
                    card_check=admission['card_check'], credibility='unknown', adopted_at=draft.get('adopted_at'))
    if draft.get('error'):
        said['error'] = draft['error']
    if draft['state'] == 'RECEIVED':
        said['next'] = {'method': 'memo.card_draft_status',
                        'arguments': {'project': draft['project'], 'draft_id': draft['id']}}
    return said
