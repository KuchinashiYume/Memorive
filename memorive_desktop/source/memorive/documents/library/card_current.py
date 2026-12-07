"""Which card version of a paper is its current card, as a person chooses it, for the library's methods
library.card_version_* (product_controller.py dispatches them here). The versions and the current one are kept by
card_versions.py; nothing here writes a card.

- history (library.card_version_history): the paper's versions, oldest first, with how each was registered, the one
  that is current, and for a card an Agent handed back when the person adopted it. As the history of an answer
  (research/workspace/answer_saves.py memo.answer_history).
- view (library.card_version_view): one version as the library's card view shows a card, read in the chunks it was
  registered with, and for an Agent's card the person's review of it (paper_review.py), kept apart from its
  admission (agent_cards.py).
- adopt (library.confirm_card_version): the person confirms an Agent's card after opening it; it becomes the paper's
  current card, and the desktop takes it into the project of the draft it came from (card_adopted, set by
  research/workspace/library_bridge.py).
- restore (library.restore_card_version): a version from the history becomes current again, as an answer's version
  is restored (memo.answer_restore). An Agent's card the person never adopted is not restored.
Both name the current version the person saw (expected_card_version_id); another one now is CARD_VERSION_CONFLICT
with the current one, and nothing changes. The old current version stays in the history.
- shown_instead: what the library's card view (card_reading.py) shows in place of the card of the task the paper's
  row shows, when a person made another version current.
"""
from __future__ import annotations

import hashlib

from memorive.documents.card_distillation.reading import card_view, places
from memorive.documents.library.agent_cards import chunks_of
from memorive.documents.library.card_versions import CardVersionDamaged
from memorive.documents.library.product_controller import LibraryProductError

# Each method's required and optional parameters.
PARAMS = {
    'library.card_version_history': ({'source_sha256'}, set()),
    'library.card_version_view': ({'source_sha256', 'card_version_id'}, set()),
    'library.open_card_version': ({'source_sha256', 'card_version_id'}, set()),
    'library.confirm_card_version': ({'source_sha256', 'card_version_id', 'expected_card_version_id'},
                                     {'expected_sha256'}),
    'library.restore_card_version': ({'source_sha256', 'card_version_id', 'expected_card_version_id'}, set()),
}


def call(library, method, p):
    required, optional = PARAMS[method]
    library._require_keys(p, required, optional)
    if library.card_versions is None:
        raise LibraryProductError('CARD_VERSIONS_UNAVAILABLE')
    source, version = str(p['source_sha256']).upper(), str(p.get('card_version_id') or '')
    if method == 'library.card_version_history':
        return history(library, source)
    if method == 'library.card_version_view':
        return view(library, source, version)
    if method == 'library.open_card_version':
        return library.paper_review.open_card_version(source, version)
    if method == 'library.confirm_card_version':
        return adopt(library, source, version, p['expected_card_version_id'], p.get('expected_sha256'))
    return restore(library, source, version, p['expected_card_version_id'])


def history(library, source):
    versions = library.card_versions
    try:
        paper = versions.list_versions(source) or {'versions': [], 'current': None}
        current = paper.get('current') or {}
        listed = []
        for v in paper['versions']:
            record = versions.read_version(source, v['card_version_id'])
            adopted = (library.paper_review.card_version_metadata(source, v['card_version_id'])['review_confirmed_at']
                       if record.get('registered_by') == 'agent_draft' else None)
            listed.append({'card_version_id': v['card_version_id'], 'revision': v['revision'],
                           'published_at': v['published_at'], 'registered_by': record.get('registered_by'),
                           'parent_card_version_id': v.get('parent_card_version_id'),
                           'current': v['card_version_id'] == current.get('card_version_id'), 'adopted_at': adopted})
    except CardVersionDamaged as error:
        raise LibraryProductError('CARD_VERSION_UNAVAILABLE') from error
    return {'schema_version': 'LibraryCardVersionHistory-v1', 'status': 'PASS', 'source_sha256': source,
            'current_card_version_id': current.get('card_version_id'), 'chosen': current.get('chosen'),
            'versions': listed}


def view(library, source, version_id):
    record, shown = _read(library, source, version_id)
    paper = library.card_versions.list_versions(source)
    listed = next(v for v in paper['versions'] if v['card_version_id'] == record['card_version_id'])
    agent = record.get('registered_by') == 'agent_draft'
    return {'schema_version': 'LibraryCardVersionView-v1', 'status': 'PASS', 'source_sha256': source,
            'card_version_id': record['card_version_id'], 'revision': listed['revision'],
            'registered_by': record.get('registered_by'), 'parent_card_version_id': record.get('parent_card_version_id'),
            'current_card_version_id': (paper.get('current') or {}).get('card_version_id'), 'view': shown,
            'review': library.paper_review.card_version_metadata(source, record['card_version_id']) if agent else None}


def adopt(library, source, version_id, expected_current, expected_sha256):
    receipt = library.paper_review.confirm_card_version(source, version_id, expected_current, expected_sha256)
    if library.card_adopted is not None:
        receipt['project'] = library.card_adopted(library.read_card_version(source, version_id))
    return receipt


def restore(library, source, version_id, expected_current):
    record = library.read_card_version(source, version_id)
    if (record.get('registered_by') == 'agent_draft'
            and not library.paper_review.card_version_metadata(source, version_id)['review_confirmed']):
        raise LibraryProductError('CARD_VERSION_NOT_ADOPTED')
    moved = library.card_versions.set_current(source, version_id, expected=expected_current, chosen='restored')
    return {**history(library, source), 'changed': moved['changed']}


def shown_instead(library, entry, has_card):
    """The paper's current version when a person made it current and it is not the card of the task the row shows
    (entry, a library entry of that task; has_card: whether the task has a card), as the card view gives it; None
    when the task's own card is to be shown. A task's card that is no version yet is shown: its registration waits,
    and it is newer and becomes current once registered (card_versions.py register)."""
    if library.card_versions is None:
        return None
    source = str(entry['source_content_sha256']).upper()
    try:
        paper = library.card_versions.list_versions(source) or {}
    except CardVersionDamaged:
        return None
    current = paper.get('current') or {}
    if not current.get('chosen') or current['card_ref']['job_id'] == entry['job_id']:
        return None
    if has_card and not any(v['job_id'] == entry['job_id'] for v in paper['versions']):
        return None
    said = {'source_sha256': source, 'card_version_id': current['card_version_id'], 'chosen': current['chosen']}
    try:
        _record, shown = _read(library, source, current['card_version_id'])
    except LibraryProductError:
        return {**said, 'status': 'CARD_UNREADABLE'}
    return {**said, 'status': 'PASS' if shown is not None else 'CARD_UNREADABLE', 'view': shown}


def _read(library, source, version_id):
    """(record, card view) of a version, its places from the chunks it was registered with while their task still
    has them as they were."""
    record = library.read_card_version(source, version_id)
    card = library.card_versions.card_snapshot(source, record['card_version_id'])
    chunks_ref = record.get('chunks_ref') or {}
    rows = []
    if chunks_ref.get('job_id'):
        try:
            rows, raw = chunks_of(library, chunks_ref['job_id'])
            if hashlib.sha256(raw).hexdigest().upper() != str(chunks_ref.get('sha256')).upper():
                rows = []
        except LibraryProductError:
            rows = []
    return record, card_view(card, places(rows, with_text=True))
