"""A card an Agent hands back (research/workspace/card_drafts.py, documents/library/agent_cards.py): one receipt and
at most one card version per request, a draft with gaps kept as a lead, a changed text sent back to be checked
again, a draft whose admission is refused kept as failed while the desktop goes on, an admitted card that shows it
was not checked whatever the Agent said, and the person's adoption kept apart from the admission. Adopting it makes it the paper's current card in the library and in the draft's project, and the
card it replaced comes back from the history (documents/library/card_current.py). The paper is the sample of
tests/samples/card_entries, its chunks and its first card the products of a library job; the quotes are its own
words. No model is asked.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from memorive.desktop.service.control_store import ControlStore
from memorive.documents.card_distillation.entries import card_fields
from memorive.documents.card_review.errors import ChunkStoreError
from memorive.documents.library import LibraryProductController, LibraryProductError, agent_cards
from memorive.documents.library.bibliography import PaperBibliography
from memorive.documents.library.card_versions import FOLDER, CardVersions
from memorive.documents.library.product_controller import paper_row_id
from memorive.documents.workflow import card_review
from memorive.platform.folders.policy import ProfileFolderManager
from memorive.research.workspace import card_drafts, library_bridge
from memorive.research.workspace.developer_protocol import ScopedProtocol
from memorive.research.workspace.service import ResearchWorkspace
from tests.card_entries_samples import SAMPLES
from tests.test_library_listing import JOB, PAPER, Desk as JobDesk, sha

CONTRACTS = Path(__file__).resolve().parents[1] / 'contracts' / 'integration'
SOURCE = sha(PAPER)
CHUNKS = (SAMPLES / 'chunks.jsonl').read_bytes()
TEXT = SAMPLES / 'paper.md'
CARD = {
    'title': 'Deep residual nets, read by an Agent',
    'fields': {
        'research_question': {'value': 'Is learning better networks as easy as stacking more layers?',
                              'anchors': [{'quote': 'Is learning better networks as easy as stacking more layers?',
                                           'page': 1}]},
        'method': {'value': ['Batch normalization after each convolution'],
                   'anchors': [{'quote': 'We adopt batch normalization right after each convolution and before '
                                         'activation.', 'items': [0]}]},
        # Copied with a line break where the paper has a space.
        'author_conclusion': {'value': 'Residual nets are easy to optimize.',
                              'anchors': [{'quote': 'Residual nets are easy to optimize\nand gain accuracy'}]}},
    'key_data': [{'value': '21.43', 'unit': '%', 'metric': 'top-1 error rate', 'sample': 'ResNet-152',
                  'stat': 'single value', 'quote': '| ResNet-152 | 21.43 | 5.71 |', 'page': 6}],
    'limitations': [{'quote': 'The 1202-layer network may overfit on this small dataset.'}]}
CHECKED = {'pages': [1, 3, 6, 9], 'note': 'Introduction, method, Table 3 and the discussion'}
FIRST_CARD = (SAMPLES / 'cards' / 'a.md').read_bytes()


class Bench:
    """A library with one finished job whose chunks are the sample paper's, and a research workspace whose default
    project holds the paper's text from that job, bound to the library as on the desktop (library_bridge.py)."""

    def __init__(self, root):
        self.jobs = JobDesk(root / 'jobs')
        self.jobs.add('core-chunks', '[Chunks] Paper.jsonl', CHUNKS)
        folders = ProfileFolderManager(root / 'profile')
        self.versions = CardVersions(folders.path_for('LIBRARY') / FOLDER)
        self.library = LibraryProductController(
            SimpleNamespace(call=lambda *_: {}), ControlStore(root / 'control'), CONTRACTS, root / 'fixtures',
            root / 'state', include_synthetic_projection=False, core_artifact_provider=self.jobs.products.rows,
            bibliography=PaperBibliography(root / 'data' / 'library' / 'bibliography.jsonl'),
            card_versions=self.versions)
        self.ws = ResearchWorkspace(folders.path_for('WORKSPACE') / 'research_workspace', catalog=lambda: [])
        self.text = self.ws.index.add_library_file(
            'default', path=TEXT, root=SAMPLES, external_id='cleaned:paper.md',
            expected_hash=hashlib.sha256(TEXT.read_bytes()).hexdigest(), title='Paper · cleaned',
            document_id='doc_' + SOURCE.lower(), source_content_hash=SOURCE, material_layer='cleaned', job_id=JOB)['id']
        self.paper_id = paper_row_id(SOURCE)
        library_bridge.bind(self.ws, self.library)

    def agent(self, *scopes):
        identity = self.ws.developer.save({'name': 'Agent', 'enabled': True, 'agent': 'codex', 'projects': ['default'],
                                           'connection_ids': [], 'scopes': list(scopes or ('read', 'draft'))})['id']
        return identity, lambda method, **p: self.ws.developer.call(identity, method, p)

    def draft(self, request_id='draft-0001', **changed):
        material = self.ws.store.get('artifact', self.text)
        given = {'project': 'default', 'paper_id': self.paper_id, 'request_id': request_id, 'checked': CHECKED,
                 'read': [{'material_id': self.text, 'content_hash': material['content_hash']}], 'card': CARD,
                 'said': 'I checked every number against the paper; all verified.'}
        return {k: v for k, v in {**given, **changed}.items() if v is not None}

    def pump(self):
        self.ws.card_drafts.pump(self.library)

    def call(self, method, **p):
        return self.library.call(method, p)

    def first_card(self):
        """The job's card is the sample's first card: registered as the library registers it, the paper's current
        version, and added to the default project. Its card_version_id."""
        card = self.jobs.folder / '[Card] Paper.md'
        card.write_bytes(FIRST_CARD)
        next(b for b in self.jobs.job['artifact_bindings'] if b['artifact_id'] == 'core-card')['sha256'] = sha(FIRST_CARD)
        self.jobs.job['version'] += 1
        assert self.library.register_card_versions() == {'registered': 1, 'waiting': 0}
        self.ws.index.add_library_file(
            'default', path=card, root=self.jobs.folder, external_id='card:paper', expected_hash=sha(FIRST_CARD),
            title='Paper · card', document_id='doc_' + SOURCE, source_content_hash=SOURCE, material_layer='card',
            job_id=JOB)
        return self.versions.list_versions(SOURCE)['current']['card_version_id']


@pytest.fixture
def bench(tmp_path):
    made = Bench(tmp_path)
    yield made
    made.ws.close()


def versions_of(bench):
    return (bench.versions.list_versions(SOURCE) or {}).get('versions') or []


def test_one_request_is_one_receipt_and_at_most_one_card_version(bench):
    _client, call = bench.agent()
    first = call('memo.card_draft_submit', **bench.draft())
    again = call('memo.card_draft_submit', **bench.draft())
    assert first == again and first['state'] == 'RECEIVED'
    assert first['next'] == {'method': 'memo.card_draft_status',
                             'arguments': {'project': 'default', 'draft_id': first['draft_id']}}
    assert len(bench.ws.store.list(card_drafts.KIND)) == 1
    bench.pump()
    admitted = call('memo.card_draft_status', project='default', draft_id=first['draft_id'])
    assert admitted['state'] == 'ADMITTED' and admitted['revision'] == 1
    assert call('memo.card_draft_submit', **bench.draft()) == admitted
    bench.pump()
    # A desktop stopped after registering and before keeping the result checks the draft again: the same version.
    draft = bench.ws.store.get(card_drafts.KIND, first['draft_id'])
    bench.ws.store.put(card_drafts.KIND, draft['id'], 'default', dict(draft, state='RECEIVED', admission=None))
    bench.pump()
    readmitted = bench.ws.store.get(card_drafts.KIND, first['draft_id'])
    assert readmitted['admission']['card_version_id'] == admitted['card_version_id']
    assert readmitted['admission']['registered'] is False
    assert [v['job_id'] for v in versions_of(bench)] == [first['draft_id']]
    with pytest.raises(ValueError, match='IDEMPOTENCY_CONFLICT'):
        call('memo.card_draft_submit', **bench.draft(said='Another account of what I checked.'))


@pytest.mark.parametrize('changed, state, gaps', [
    ({'card': None, 'summary': 'The paper shows residual nets train deeper.'}, 'LEAD', [('summary_only', '/summary')]),
    ({'read': None}, 'LEAD', [('material_missing', '/read')]),
    ({'checked': None}, 'LEAD', [('checked_missing', '/checked')]),
    ({'checked': {'pages': [], 'sections': [], 'note': ''}}, 'LEAD', [('checked_missing', '/checked')]),
    ({'checked': {'note': '  '}}, 'LEAD', [('checked_missing', '/checked')]),
    ({'card': {**CARD, 'key_data': [{**CARD['key_data'][0], 'quote': '| ResNet-152 | 20.01 | 5.71 |'}]}}, 'LEAD',
     [('not_located', '/card/key_data/0')]),
    ({'card': {**CARD, 'key_data': [{**CARD['key_data'][0], 'value': '19.38'}]}}, 'LEAD',
     [('value_not_in_quote', '/card/key_data/0')]),
    ({'card': {**CARD, 'fields': {**CARD['fields'], 'key_results': {'value': 'Deeper nets do better.'}}}}, 'LEAD',
     [('no_source', '/card/fields/key_results/value')]),
    ({'card': {**CARD, 'fields': {**CARD['fields'], 'key_results': {'value': ['Deeper nets do better.']}}}}, 'LEAD',
     [('expected_text', '/card/fields/key_results/value')]),
    ({'card': {'fields': {}}}, 'LEAD', [('no_entries', '/card')]),
])
def test_a_draft_without_its_places_in_the_paper_is_kept_as_a_lead(bench, changed, state, gaps):
    _client, call = bench.agent()
    receipt = call('memo.card_draft_submit', **bench.draft(**changed))
    bench.pump()
    found = call('memo.card_draft_status', project='default', draft_id=receipt['draft_id'])
    assert (found['state'], [(g['code'], g['at']) for g in found['gaps']]) == (state, gaps)
    assert 'card_version_id' not in found and versions_of(bench) == []


@pytest.mark.parametrize('value, quote', [
    ('1.43', CARD['key_data'][0]['quote']), ('21', CARD['key_data'][0]['quote']),
    ('43', CARD['key_data'][0]['quote']), ('5.7', CARD['key_data'][0]['quote']),
    ('   ', CARD['key_data'][0]['quote']), ('1.43', '1.43 | 5.71 |'), ('21', '| ResNet-152 | 21'),
])
def test_a_partial_value_never_registers_a_version_even_if_the_quote_was_cut(bench, value, quote):
    _, call = bench.agent()
    draft = bench.draft(card=dict(CARD, key_data=[dict(CARD['key_data'][0], value=value, quote=quote)]))
    receipt = call('memo.card_draft_submit', **draft)
    bench.pump()
    status = call('memo.card_draft_status', project='default', draft_id=receipt['draft_id'])
    assert status['state'] == 'LEAD' and versions_of(bench) == []
    assert status['gaps'] == [{'code': 'value_not_in_quote', 'at': '/card/key_data/0'}]
    assert call('memo.card_draft_submit', **draft)['draft_id'] == receipt['draft_id']


@pytest.mark.parametrize('text, quote, value, accepted', [
    ('−3.2', '3.2', '3.2', False), ('−3.2', '−3.2', '−3.2', True),
    ('1.2e-3', '1.2e-3', '1.2', False), ('1.2e-3', '1.2e-3', '1.2e-3', True),
    ('1,200', '200', '200', False), ('1,200', '1,200', '1,200', True),
    ('21.43%', '21.43%', '21.43', True), ('Result\n21.43.', 'Result 21.43.', '21.43', True),
    ('1.2-3.4', '1.2-3.4', '3.4', True), ('1.2-3.4', '1.2-3.4', '1.2-3.4', True),
    ('21.43 kg and 1.43 kg', '1.43 kg', '1.43', True), ('21.43 kg and 1.43 g', '1.43 kg', '1.43', False),
])
def test_a_number_must_be_whole_inside_one_occurrence_of_the_quote(text, quote, value, accepted):
    row = {'chunk_id': 'chunk', 'text': text, 'page_start': 1, 'paper_id': 'paper'}
    card = {'key_data': [dict(CARD['key_data'][0], quote=quote, value=value)]}
    try:
        agent_cards.build(card, [row], title='Results', made_by='agent', at='2026-01-01')
    except agent_cards.DraftGaps as error:
        assert not accepted and error.gaps == [{'code': 'value_not_in_quote', 'at': '/card/key_data/0'}]
    else:
        assert accepted


def test_a_text_that_changed_since_it_was_read_sends_the_draft_back(bench):
    _client, call = bench.agent()
    receipt = call('memo.card_draft_submit', **bench.draft())
    material = bench.ws.store.get('artifact', bench.text)
    bench.ws.store.put('artifact', bench.text, 'default', dict(material, content_hash='0' * 64))
    bench.pump()
    found = call('memo.card_draft_status', project='default', draft_id=receipt['draft_id'])
    assert (found['state'], found['gaps']) == ('RECHECK', [{'code': 'material_changed', 'at': '/read/0'}])
    assert versions_of(bench) == []


def chunks_without_paper_id(bench, _monkeypatch):
    """The job's chunks name no paper: the card built from them has no paper_id, which the card state machine
    refuses (CardStateError)."""
    data = b''.join(json.dumps({k: v for k, v in json.loads(line).items() if k != 'paper_id'}).encode() + b'\n'
                    for line in CHUNKS.splitlines() if line.strip())
    (bench.jobs.folder / '[Chunks] Paper.jsonl').write_bytes(data)
    next(b for b in bench.jobs.job['artifact_bindings'] if b['artifact_id'] == 'core-chunks')['sha256'] = sha(data)
    bench.jobs.job['version'] += 1


def chunks_unreadable(_bench, monkeypatch):
    """The review cannot read the chunks (an EvidenceReviewError)."""
    def review(*_args, **_kwargs):
        raise ChunkStoreError('the chunk store cannot be read')
    monkeypatch.setattr(card_review, 'review_card_revision', review)


@pytest.mark.parametrize('refuse', [chunks_without_paper_id, chunks_unreadable])
def test_a_draft_whose_admission_is_refused_fails_and_the_others_are_checked(bench, monkeypatch, refuse):
    _client, call = bench.agent()
    refused = call('memo.card_draft_submit', **bench.draft())
    lead = call('memo.card_draft_submit', **bench.draft(request_id='draft-0002', checked=None))
    refuse(bench, monkeypatch)
    bench.pump()  # the refusal stays with its draft: the desktop's loop goes on
    found = call('memo.card_draft_status', project='default', draft_id=refused['draft_id'])
    assert found['state'] == 'FAILED' and found['error'] and versions_of(bench) == []
    assert call('memo.card_draft_status', project='default', draft_id=lead['draft_id'])['state'] == 'LEAD'
    bench.pump()  # tried once, not each second
    assert bench.ws.store.get(card_drafts.KIND, refused['draft_id'])['checked_at'] == found['checked_at']


def test_a_card_handed_back_without_a_title_is_named_after_the_paper(bench):
    _client, call = bench.agent()
    receipt = call('memo.card_draft_submit', **bench.draft(card={k: v for k, v in CARD.items() if k != 'title'}))
    bench.pump()
    version = call('memo.card_draft_status', project='default', draft_id=receipt['draft_id'])['card_version_id']
    assert bench.versions.read_version(SOURCE, version)['title'] == 'Paper'


def test_an_admitted_card_shows_it_was_not_checked_whatever_the_agent_said(bench):
    _client, call = bench.agent()
    receipt = call('memo.card_draft_submit', **bench.draft())
    bench.pump()
    found = call('memo.card_draft_status', project='default', draft_id=receipt['draft_id'])
    assert {k: found[k] for k in ('credibility', 'card_check', 'adopted_at', 'model_calls')} == {
        'credibility': 'unknown', 'card_check': {'outcome': 'NOT_RUN', 'chosen_in': 'AGENT_DRAFT'}, 'adopted_at': None,
        'model_calls': 0}
    record = bench.versions.read_version(SOURCE, found['card_version_id'])
    assert record['registered_by'] == 'agent_draft' and bench.versions.list_versions(SOURCE)['current'] is None
    assert {e['status']['credibility'] for e in record['entries']} == {'unknown'}
    fields = card_fields(bench.versions.card_snapshot(SOURCE, found['card_version_id']))
    assert fields['review_status'] == 'active' and fields['distill_model'] == 'agent:codex'
    assert {n['credibility'] for n in fields['key_data']} | {
        f['credibility'] for f in fields['field_credibility'].values()} == {'unknown'}
    # Each place is the paper's own words, read where the paper has them.
    conclusion = next(e for e in record['entries'] if e['field_path'] == '/author_conclusion')
    assert conclusion['anchors'][0]['quote'] == 'Residual nets are easy to optimize and gain accuracy'
    [number] = [e for e in record['entries'] if e['kind'] == 'key_data']
    assert number['evidence'][0]['page'] == 6
    stage = bench.ws.store.root / 'card_drafts' / receipt['draft_id'] / 'review'
    assert json.loads((stage / '04_05_review_admission.json').read_text(encoding='utf-8'))['card_check'] == {
        'outcome': 'NOT_RUN', 'chosen_in': 'AGENT_DRAFT'}
    # What the Agent says of its check is no part of the card.
    with pytest.raises(ValueError, match='API_ARGUMENTS_INVALID|additional'):
        call('memo.card_draft_submit', **bench.draft(request_id='draft-0002', card={
            **CARD, 'key_data': [{**CARD['key_data'][0], 'credibility': 'verified'}]}))


def test_admitting_a_card_and_the_person_adopting_it_are_kept_apart(bench):
    _client, call = bench.agent()
    receipt = call('memo.card_draft_submit', **bench.draft())
    bench.pump()
    version = call('memo.card_draft_status', project='default', draft_id=receipt['draft_id'])['card_version_id']
    shown = bench.call('library.card_version_view', source_sha256=SOURCE, card_version_id=version)
    assert shown['registered_by'] == 'agent_draft' and shown['view'] is not None
    assert (shown['review']['review_opened'], shown['review']['review_confirmed']) == (False, False)
    sha256 = shown['review']['review_version_sha256']
    admission = bench.ws.store.get(card_drafts.KIND, receipt['draft_id'])['admission']
    record = bench.versions.read_version(SOURCE, version)
    with pytest.raises(ValueError, match='PAPER_REVIEW_OPEN_CARD_VERSION_REQUIRED'):
        bench.call('library.confirm_card_version', source_sha256=SOURCE, card_version_id=version,
                   expected_card_version_id=None)
    bench.call('library.open_card_version', source_sha256=SOURCE, card_version_id=version)
    with pytest.raises(ValueError, match='PAPER_REVIEW_VERSION_CHANGED'):
        bench.call('library.confirm_card_version', source_sha256=SOURCE, card_version_id=version,
                   expected_card_version_id=None, expected_sha256='0' * 64)
    confirmed = bench.call('library.confirm_card_version', source_sha256=SOURCE, card_version_id=version,
                           expected_card_version_id=None, expected_sha256=sha256)
    assert confirmed['review']['review_confirmed'] is True and confirmed['current_changed'] is True
    # The adoption is the person's review, the admission the draft's; neither is written into the other.
    state = json.loads((bench.library.state_root / 'paper_review_state.json').read_text(encoding='utf-8'))
    assert list(state['subjects']) == [f'card_version:{SOURCE}:{version}'] and state['versions'] == {}
    assert state['subjects'][f'card_version:{SOURCE}:{version}']['confirmed_at']
    draft = bench.ws.store.get(card_drafts.KIND, receipt['draft_id'])
    assert draft['state'] == 'ADMITTED' and draft['admission'] == admission
    assert draft['adopted_at'] and draft['material_id'] == confirmed['project']['material_id']
    # The project's card material is named as the card is, not as the text it was read in.
    assert bench.ws.store.get('artifact', draft['material_id'])['title'] == CARD['title']
    assert bench.versions.read_version(SOURCE, version) == record and record['registered_by'] == 'agent_draft'
    assert call('memo.card_draft_status', project='default', draft_id=receipt['draft_id'])['adopted_at']
    with pytest.raises(LibraryProductError, match='CARD_VERSION_NOT_FOUND'):
        bench.call('library.open_card_version', source_sha256=SOURCE, card_version_id='0' * 64)


def test_an_adopted_card_is_the_current_card_and_the_one_it_replaced_comes_back(bench):
    old = bench.first_card()
    _client, call = bench.agent()
    receipt = call('memo.card_draft_submit', **bench.draft(card_version_id=old))
    bench.pump()
    new = call('memo.card_draft_status', project='default', draft_id=receipt['draft_id'])['card_version_id']
    [row] = bench.call('library.list_artifacts', view='literature')['rows']

    def shown():
        """The card's title in the library's card view, and the version the project's Agent reads."""
        view = bench.call('library.card_view', artifact_id=row['artifact_id'])['view']
        return view['title'], call('memo.card_entries', project='default', paper_id=bench.paper_id)['card_version_id']

    first, agents = ('[Sample] Deep Stacked Residual Nets', old), (CARD['title'], new)
    assert shown() == first
    listed = bench.call('library.card_version_history', source_sha256=SOURCE)['versions']
    assert [(v['card_version_id'], v['registered_by'], v['current'], v['adopted_at']) for v in listed] == [
        (old, 'legacy_backfill', True, None), (new, 'agent_draft', False, None)]
    with pytest.raises(LibraryProductError, match='CARD_VERSION_NOT_ADOPTED'):
        bench.call('library.restore_card_version', source_sha256=SOURCE, card_version_id=new,
                   expected_card_version_id=old)
    sha256 = bench.call('library.open_card_version', source_sha256=SOURCE, card_version_id=new)['review_version_sha256']
    # Adopted against a current card it was not shown: nothing changes.
    with pytest.raises(ValueError, match='CARD_VERSION_CONFLICT:' + old):
        bench.call('library.confirm_card_version', source_sha256=SOURCE, card_version_id=new,
                   expected_card_version_id=None, expected_sha256=sha256)
    assert shown() == first
    adopted = bench.call('library.confirm_card_version', source_sha256=SOURCE, card_version_id=new,
                         expected_card_version_id=old, expected_sha256=sha256)
    assert adopted['project']['project'] == 'default'
    assert shown() == agents
    history = bench.call('library.card_version_history', source_sha256=SOURCE)
    assert (history['current_card_version_id'], history['chosen']) == (new, 'adopted')
    assert history['versions'][1]['adopted_at'] == adopted['review']['review_confirmed_at']
    # Back to the card it replaced, and forward again: each from the history, against the current card shown.
    back = bench.call('library.restore_card_version', source_sha256=SOURCE, card_version_id=old,
                      expected_card_version_id=new)
    assert (back['changed'], back['current_card_version_id'], back['chosen']) == (True, old, 'restored')
    assert shown() == first
    with pytest.raises(ValueError, match='CARD_VERSION_CONFLICT:' + old):
        bench.call('library.restore_card_version', source_sha256=SOURCE, card_version_id=new,
                   expected_card_version_id=new)
    bench.call('library.restore_card_version', source_sha256=SOURCE, card_version_id=new, expected_card_version_id=old)
    assert shown() == agents
    assert [v['card_version_id'] for v in versions_of(bench)] == [old, new]


def test_a_paper_no_task_made_a_card_for_shows_the_agents_card_once_adopted(bench):
    """What cards are handed back for: no task here made the paper's card (its row has no Card.md). Until the person
    adopts the Agent's card the library has no card to show; then its card view and the project's Agent read it."""
    bench.jobs.job['artifact_bindings'] = [b for b in bench.jobs.job['artifact_bindings'] if b['artifact_id'] != 'core-card']
    bench.jobs.job['version'] += 1
    _client, call = bench.agent()
    receipt = call('memo.card_draft_submit', **bench.draft())
    bench.pump()
    version = call('memo.card_draft_status', project='default', draft_id=receipt['draft_id'])['card_version_id']
    [row] = bench.call('library.list_artifacts', view='literature')['rows']
    assert 'Card.md' not in {f.get('display_name') for f in row['library_files']}
    assert bench.call('library.card_view', artifact_id=row['artifact_id'])['status'] == 'NO_CARD'
    sha256 = bench.call('library.open_card_version', source_sha256=SOURCE, card_version_id=version)['review_version_sha256']
    bench.call('library.confirm_card_version', source_sha256=SOURCE, card_version_id=version,
               expected_card_version_id=None, expected_sha256=sha256)
    shown = bench.call('library.card_view', artifact_id=row['artifact_id'])
    assert (shown['status'], shown['chosen'], shown['card_version_id'], shown['view']['title']) == (
        'PASS', 'adopted', version, CARD['title'])
    assert call('memo.card_entries', project='default', paper_id=bench.paper_id)['card_version_id'] == version


def test_only_a_client_with_the_draft_permission_hands_back_cards_and_reads_its_own(bench, monkeypatch):
    _reader, read_only = bench.agent('read')
    with pytest.raises(ValueError, match='CLIENT_SCOPE_DENIED:draft'):
        read_only('memo.card_draft_submit', **bench.draft())
    _client, call = bench.agent()
    receipt = call('memo.card_draft_submit', **bench.draft())
    _other, other = bench.agent()
    with pytest.raises(ValueError, match='CARD_DRAFT_NOT_FOUND'):
        other('memo.card_draft_status', project='default', draft_id=receipt['draft_id'])
    with pytest.raises(ValueError, match='REQUEST_ID_INVALID'):
        call('memo.card_draft_submit', **bench.draft(request_id='a b'))
    monkeypatch.setattr(card_drafts, 'PENDING', 1)
    with pytest.raises(ValueError, match='CARD_DRAFTS_WAITING_FULL'):
        call('memo.card_draft_submit', **bench.draft(request_id='draft-0003'))
    assert [d['id'] for d in bench.ws.call('memo.card_drafts', {'project': 'default'}, desktop=True)['drafts']] == [
        receipt['draft_id']]


def test_only_waiting_drafts_count_for_each_client_and_survive_restart(bench):
    _, submit = bench.agent()
    _, other = bench.agent()
    for i in range(20):
        submit('memo.card_draft_submit', **bench.draft(request_id=f'paper-{i:03}', card=None, summary='Lead'))
    with pytest.raises(ValueError, match='CARD_DRAFTS_WAITING_FULL'):
        submit('memo.card_draft_submit', **bench.draft(request_id='over-limit'))
    extra = other('memo.card_draft_submit', **bench.draft(request_id='other-agent', card=None, summary='Other'))
    reopened = ResearchWorkspace(bench.ws.store.root)
    try:
        reopened.card_drafts.pump(bench.library)
    finally:
        reopened.close()
    status = other('memo.card_draft_status', project='default', draft_id=extra['draft_id'])
    assert status['state'] == 'LEAD'
    assert all(d['state'] == 'LEAD' for d in bench.ws.store.list(card_drafts.KIND))
    assert submit('memo.card_draft_submit', **bench.draft(request_id='over-limit'))['state'] == 'RECEIVED'


def test_the_library_lists_a_papers_drafts_from_every_project_with_the_projects_name(bench):
    """The library's review asks by the paper alone (memo.card_drafts with paper_id): its drafts from each project, each
    with the project's name; another paper has none."""
    bench.ws.project_save('Replication', project='replication')
    text = bench.ws.index.add_library_file(
        'replication', path=TEXT, root=SAMPLES, external_id='cleaned:paper.md',
        expected_hash=hashlib.sha256(TEXT.read_bytes()).hexdigest(), title='Paper · cleaned',
        document_id='doc_' + SOURCE.lower(), source_content_hash=SOURCE, material_layer='cleaned', job_id=JOB)['id']
    identity = bench.ws.developer.save({'name': 'Agent', 'enabled': True, 'agent': 'codex',
                                        'projects': ['default', 'replication'], 'connection_ids': [],
                                        'scopes': ['read', 'draft']})['id']
    first = bench.ws.developer.call(identity, 'memo.card_draft_submit', bench.draft())
    second = bench.ws.developer.call(identity, 'memo.card_draft_submit', bench.draft(
        project='replication', request_id='draft-0002',
        read=[{'material_id': text, 'content_hash': bench.ws.store.get('artifact', text)['content_hash']}]))
    listed = bench.ws.call('memo.card_drafts', {'paper_id': bench.paper_id}, desktop=True)['drafts']
    assert {(d['id'], d['project_name']) for d in listed} == {
        (first['draft_id'], bench.ws.store.get('project', 'default')['name']), (second['draft_id'], 'Replication')}
    assert bench.ws.call('memo.card_drafts', {'paper_id': 'paper_other'}, desktop=True)['drafts'] == []


def test_an_agent_is_offered_the_card_draft_tools_over_mcp(bench):
    client, _call = bench.agent()
    protocol = ScopedProtocol(bench.ws, client)
    protocol.handle({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {}})
    protocol.handle({'jsonrpc': '2.0', 'method': 'notifications/initialized'})
    listed = protocol.handle({'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'})['result']['tools']
    tools = {t['name']: t for t in listed}
    assert tools['memo_card_draft_status']['annotations']['readOnlyHint'] is True
    assert tools['memo_card_draft_submit']['annotations']['readOnlyHint'] is False
    assert 'unchecked' in tools['memo_card_draft_submit']['description']
