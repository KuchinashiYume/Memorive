"""An Agent's card of a paper, from the draft it handed back (research/workspace/card_drafts.py takes the draft in):
checked word for word against the paper's text the library holds, written as a card task writes a card, admitted
and kept as a version of the paper's card. The library's side of a draft:

- build: every quote of the draft looked for in the paper's chunks (locate), and the card's front matter written by
  card_distillation/card.py build_card with the passages found. build_card starts every field and number unchecked,
  with its mark, so nothing an Agent says it checked comes through. A quote not found, a number not in its own
  quote, and an entry of the card with no place in the paper are gaps; a card with gaps is not admitted.
- admit: the card admitted as a card task admits one with the card check (node 04) turned off
  (workflow/card_review.py review_card_revision with grading.admit_unreviewed; its receipt says card_check NOT_RUN,
  chosen in AGENT_DRAFT) and registered as a version of the paper (card_versions.py register, registered_by
  agent_draft). The version's card reference names the draft as its task, so one draft is at most one version
  however often it is admitted; the version does not become the paper's current card. The files of the admission
  stay in the draft's folder under stage_root.
- view: a version as the library's card view shows a card, with the person's review of it (paper_review.py),
  which is kept apart from the admission.
No model is called here.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from memorive.documents.card_distillation.card import CONTENT_FIELDS, LIST_FIELDS, build_card, write_card
from memorive.documents.card_distillation.config import CARD_SCHEMA_VERSION
from memorive.documents.card_distillation.entries import card_entries
from memorive.documents.card_distillation.reading import card_view, places
from memorive.documents.library.product_controller import LibraryProductError

# The parts of a comparison a draft gives, as a card writes them (comparison_context).
COMPARISON_PARTS = ('object', 'condition', 'groups', 'scale', 'time', 'scenario', 'applicability')
KEY_DATA_PARTS = ('value', 'unit', 'metric', 'sample', 'stat')
CARD_CHECK = {'outcome': 'NOT_RUN', 'chosen_in': 'AGENT_DRAFT'}
# Where an entry of the card stands in the draft (research/workspace/card_drafts.py SCHEMAS), for the gaps.
DRAFT_PATHS = (('/key_data/', '/card/key_data/'), ('/comparison_context/', '/card/comparisons/'),
               ('/author_limitations_outlook/limitations/', '/card/limitations/'),
               ('/author_limitations_outlook/outlook/', '/card/outlook/'))


class DraftGaps(Exception):
    """The card cannot be admitted: gaps, each {code, at (a JSON Pointer into the draft), quote?}."""

    def __init__(self, gaps):
        super().__init__('CARD_DRAFT_GAPS')
        self.gaps = gaps


def chunks_of(library, job_id):
    """(rows in file order, the file's bytes) of the chunks of the task whose text the draft was read in."""
    files = [f for f in library.core_job_files(job_id, (), optional={'CORE_CHUNKS'})
             if f[1]['artifact_kind'] == 'CORE_CHUNKS']
    if len(files) != 1:
        raise LibraryProductError('CARD_DRAFT_ORIGINAL_UNREADABLE')
    raw = files[0][3]
    rows = []
    for line in raw.decode('utf-8-sig', errors='replace').splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get('chunk_id'):
            rows.append(row)
    return rows, raw


def locate(quote, page, rows):
    """(row, the words as the paper writes them) of the first passage that holds the quote, those on the given page
    first; spaces and line breaks may differ. None when no passage holds it."""
    words = quote.split()
    if not words:
        return None
    loose = re.compile(r'\s+'.join(map(re.escape, words)))

    def on_page(row):
        first = row.get('page_start') or 0
        return isinstance(page, int) and first <= page <= (row.get('page_end') or first)
    for row in [r for r in rows if on_page(r)] + [r for r in rows if not on_page(r)]:
        text = str(row.get('text') or '')
        if quote in text:
            return row, quote
        found = loose.search(text)
        if found:
            return row, found.group(0)
    return None


def build(card, rows, *, title, made_by, at):
    """The card's front matter from the draft's card and the paper's chunk rows; DraftGaps when anything has no
    place in the paper."""
    gaps = []

    def anchor(given, at_path, items=None):
        quote = str(given.get('quote') or '').strip()
        if not quote:
            gaps.append({'code': 'no_quote', 'at': at_path})
            return None
        found = locate(quote, given.get('page'), rows)
        if found is None:
            gaps.append({'code': 'not_located', 'at': at_path, 'quote': quote[:160]})
            return None
        row, words = found
        made = {'chunk_id': row['chunk_id'], 'quote': words, 'section_page': _section_page(row)}
        if items is not None:
            made['items'] = items
        return made

    fields, by_field = {}, {}
    given_fields = card.get('fields') or {}
    for name in CONTENT_FIELDS:
        given = given_fields.get(name) or {}
        value = given.get('value')
        if isinstance(value, list) and name not in LIST_FIELDS:
            gaps.append({'code': 'expected_text', 'at': f'/card/fields/{name}/value'})
        fields[name] = (list(value) if isinstance(value, list) else [value] if value else []) if name in LIST_FIELDS \
            else (value if isinstance(value, str) and value.strip() else None)
        by_field[name] = []
        for i, given_anchor in enumerate(given.get('anchors') or []):
            items = given_anchor.get('items')
            if items is not None and (name not in LIST_FIELDS or any(n >= len(fields[name]) for n in items)):
                gaps.append({'code': 'items_out_of_range', 'at': f'/card/fields/{name}/anchors/{i}'})
                continue
            made = anchor(given_anchor, f'/card/fields/{name}/anchors/{i}', items)
            if made:
                by_field[name].append(made)
    key_data = []
    for i, number in enumerate(card.get('key_data') or []):
        made = anchor(number, f'/card/key_data/{i}')
        if made and str(number.get('value') or '').strip() not in made['quote']:
            gaps.append({'code': 'value_not_in_quote', 'at': f'/card/key_data/{i}'})
        key_data.append({**{k: number.get(k) for k in KEY_DATA_PARTS},
                         'quote': made['quote'] if made else number.get('quote'),
                         'chunk_id': made['chunk_id'] if made else None, 'needs_review': True})
    comparisons = []
    for i, comparison in enumerate(card.get('comparisons') or []):
        anchors = [anchor(a, f'/card/comparisons/{i}/anchors/{n}') for n, a in enumerate(comparison.get('anchors') or [])]
        comparisons.append({**{k: comparison.get(k) for k in COMPARISON_PARTS},
                            'anchors': [{k: a[k] for k in ('chunk_id', 'quote', 'section_page')} for a in anchors if a]})
    said = {}
    for block in ('limitations', 'outlook'):
        said[block] = []
        for i, item in enumerate(card.get(block) or []):
            made = anchor(item, f'/card/{block}/{i}')
            if made:
                said[block].append({'quote': made['quote'], 'chunk_id': made['chunk_id']})
    owners = {row.get('data_ownership') for row in rows}
    fm = build_card(paper_id=str(rows[0].get('paper_id') or '') if rows else '', title=title,
                    data_ownership=owners.pop() if len(owners) == 1 and None not in owners else 'unknown',
                    fields=fields, by_field=by_field, distill_model=made_by, distilled_at=at,
                    schema_version=CARD_SCHEMA_VERSION, key_data=key_data,
                    aux={'comparison_context': comparisons, 'author_limitations_outlook': said})
    if not gaps:
        gaps = _unplaced(fm)
    if gaps:
        raise DraftGaps(gaps)
    return fm


def admit(library, *, draft_id, source_sha256, chunks_job, rows, raw, fm, parent, stage_root):
    """The card admitted and registered; {card_version_id, revision, registered, card_sha256, chunks_ref,
    card_check}. Run again for the same draft it reads its own files back and gives the same version."""
    folder = Path(stage_root) / draft_id
    paper = folder / 'paper'
    paper.mkdir(parents=True, exist_ok=True)
    name = 'agent_' + draft_id[-12:]
    chunks = paper / f'[Chunks]{name}.jsonl'
    if not chunks.exists():
        chunks.write_bytes(raw)
    card = folder / f'[Card]{name}.md'
    if not card.exists():
        write_card(card, fm)
    from memorive.documents.card_review.grading import admit_unreviewed
    from memorive.documents.workflow.card_review import review_card_revision
    review_card_revision(card, paper, folder / 'review', reviewer=admit_unreviewed, card_check=CARD_CHECK)
    admitted = (paper / card.name).read_bytes()
    card_sha256 = hashlib.sha256(admitted).hexdigest().upper()
    chunks_ref = {'job_id': chunks_job, 'artifact_id': 'core-chunks', 'sha256': hashlib.sha256(raw).hexdigest().upper()}
    registered = library.card_versions.register(
        {'source_sha256': source_sha256, 'job_id': draft_id, 'artifact_id': 'core-card', 'sha256': card_sha256},
        admitted, rows, chunks_ref=chunks_ref, parent=parent, registered_by='agent_draft', current='keep')
    return {'card_version_id': registered['card_version_id'], 'revision': registered['revision'],
            'registered': registered['registered'], 'card_sha256': card_sha256, 'chunks_ref': chunks_ref,
            'card_check': dict(CARD_CHECK)}


def view(library, source_sha256, card_version_id):
    """A card version for the review: the card as the library's card view shows one (card_reading.py), read in the
    chunks it was registered with when their task still has them, and the person's review of the version."""
    source = str(source_sha256).upper()
    record = library.read_card_version(source, str(card_version_id))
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
    listed = next(v for v in library.card_versions.list_versions(source)['versions']
                  if v['card_version_id'] == record['card_version_id'])
    return {'schema_version': 'LibraryCardVersionView-v1', 'status': 'PASS', 'source_sha256': source,
            'card_version_id': record['card_version_id'], 'revision': listed['revision'],
            'registered_by': record.get('registered_by'), 'parent_card_version_id': record.get('parent_card_version_id'),
            'view': card_view(card, places(rows, with_text=True)),
            'review': library.paper_review.card_version_metadata(source, record['card_version_id'])}


def draft_path(field_path):
    """Where an entry of the card (its field_path) stands in the draft."""
    for card_part, draft_part in DRAFT_PATHS:
        if field_path.startswith(card_part):
            return draft_part + field_path[len(card_part):]
    name, _, index = field_path.strip('/').partition('/')
    return f'/card/fields/{name}/value' + (f'/{index}' if index else '')


def _unplaced(fm):
    """A gap for each entry of the card with no place in the paper: no anchor of its own or of its field."""
    written = ('---\n' + json.dumps(fm, ensure_ascii=False) + '\n---\n').encode('utf-8')
    projected = card_entries(written)
    entries = projected['entries'] if projected else []
    if not entries:
        return [{'code': 'no_entries', 'at': '/card'}]
    return [{'code': 'no_source', 'at': draft_path(e['field_path'])} for e in entries
            if not any(a.get('chunk_id') for a in e['anchors'])]


def _section_page(row):
    section = str(row.get('section_path') or '').strip()
    page = row.get('page_start')
    return ' '.join(p for p in (section, f'p.{page}' if page is not None else '') if p) or None
