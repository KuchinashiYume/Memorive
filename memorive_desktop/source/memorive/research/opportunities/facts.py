"""Paper fact sheets, which research opportunities are found from: one per processed paper, from its
card and chunks. Each fact has an id (paper.fact), its card field and its place in the paper when the
card gives one for it; places the card gives only for a whole field are kept as candidates. Only what
the card says; nothing is inferred.
"""
from __future__ import annotations

import json
from pathlib import Path

import yaml

from memorive.documents.front_matter import split_front_matter
from memorive.research.common import sha

LIST_FIELDS = ('research_object', 'method', 'boundary_conditions')
# The files of a paper a follow-up conversation reads: its card, cleaned text and analysis.
LIBRARY_FILES = ('CORE_CARD', 'CORE_CLEAN_DOCUMENT', 'CORE_ANALYSIS')
CONTEXT_PARTS = (('object', '对象'), ('condition', '条件'), ('groups', '分组'), ('scale', '尺度'),
                 ('time', '时间'), ('scenario', '场景'), ('applicability', '适用'))


def card_fields(path: Path) -> dict:
    parts = split_front_matter(Path(path).read_text(encoding='utf-8'))
    value = yaml.safe_load(parts[1]) if parts else None
    return value if isinstance(value, dict) else {}


def chunk_texts(path: Path | None) -> dict[str, dict]:
    """chunk id -> {text, page, section} of a paper's chunks file."""
    if path is None or not Path(path).is_file():
        return {}
    chunks = {}
    for line in Path(path).read_text(encoding='utf-8').splitlines():
        if line.strip():
            row = json.loads(line)
            chunks[row['chunk_id']] = {'text': row.get('text') or '', 'page': row.get('page_start'),
                                       'section': row.get('section_path')}
    return chunks


EMPTY = {'未给', 'None', 'null', 'Not given', 'not given', 'n/a', 'N/A'}


def _clean(value) -> str:
    if isinstance(value, list):
        parts = (_clean(item) for item in value)
        return '；'.join(part for part in parts if part)
    text = ' '.join(str(value or '').split())
    return '' if text in EMPTY else text


def _given(value) -> str:
    """A card's "label: value | label: value" text without the parts it marks as not given."""
    parts = [part.strip() for part in _clean(value).split(' | ')]
    return ' | '.join(part for part in parts if part and part.rsplit(':', 1)[-1].strip() not in EMPTY)


def _field_anchors(card: dict, field: str) -> list[dict]:
    """The anchors a card gives for one field, as [{chunk_id, quote}]. A v1 card's one anchor for the
    whole card, and a v2 or v3 page with no chunks, are anchors without a place (the chunk of the whole
    card is no field's place)."""
    source_anchor = card.get('source_anchor')
    if not isinstance(source_anchor, dict):
        return []
    by_field = source_anchor.get('by_field')
    if not isinstance(by_field, dict):
        # COMPATIBILITY (兼容): v1 cards give one anchor for the whole card.
        return [{'chunk_id': None, 'quote': None}] if source_anchor.get('chunk_id') or source_anchor.get('section_page') else []
    rows = by_field.get(field)
    if isinstance(rows, dict):
        # COMPATIBILITY (兼容): v2, v3 cards write {section_page, chunk_ids}. Read as a list, it raised KeyError: 0.
        anchors = [{'chunk_id': chunk_id, 'quote': None} for chunk_id in rows.get('chunk_ids') or []]
        return anchors or ([{'chunk_id': None, 'quote': None}] if rows.get('section_page') else [])
    return [row for row in rows or [] if isinstance(row, dict)]


def _located(anchors, chunks: dict[str, dict], *, own=False, part=False) -> dict:
    """A fact's place and quote from the anchors the card gives for it, and its location_status.

    quote, chunk_id, page and section are the card's own statement of the place; location_status sums
    up how far that place is known, in the names of the entry locations, and is left out when nothing
    is known beyond the card's statement. An anchor the card gives for this very item (own: a key_data
    entry, a limitation) is its place. The one anchor of a field the fact is gives place and quote too:
    field_level_only. Several anchors, or anchors of a field the fact is only a part of (part), move to
    candidates: which of them supports the fact is not known, so it gets no quote, and a chunk only when
    all anchors of the whole field are in that chunk; field_level_only too. source_unavailable: a chunk
    is named but the paper's chunks cannot be read now.
    Before, the field's first anchor was taken: a COCO result in a paragraph of results showed the page
    of the ImageNet table quoted first, and that quote's numbers passed finder.py's number check as the
    fact's.
    """
    no_place = {'quote': None, 'chunk_id': None, 'page': None, 'section': None}
    seen = []
    for anchor in anchors:
        key = (anchor.get('chunk_id') or None, _clean(anchor.get('quote')) or None)
        if any(key) and key not in seen:
            seen.append(key)
    if not seen:
        # The field has an anchor without a place (v1, a v2 page), or there is none at all.
        return no_place | ({'location_status': 'field_level_only'} if anchors and not own else {})
    places = []
    for chunk_id, quote in seen:
        chunk = chunks.get(chunk_id or '') or {}
        places.append({'quote': quote, 'chunk_id': chunk_id, 'page': chunk.get('page'), 'section': chunk.get('section')})
    unreadable = not chunks and any(place['chunk_id'] for place in places)
    if len(places) == 1 and not part:
        status = 'source_unavailable' if unreadable else None if own else 'field_level_only'
        return places[0] | ({'location_status': status} if status else {})
    one_chunk = len({place['chunk_id'] for place in places}) == 1 and places[0]['chunk_id']
    shared = places[0] if one_chunk and not part else {}
    return no_place | {key: shared.get(key) for key in ('chunk_id', 'page', 'section')} | {
        'location_status': 'source_unavailable' if unreadable else 'field_level_only', 'candidates': places}


def sheet(number: int, card: dict, chunks: dict[str, dict]) -> list[dict]:
    """The facts of one card, each with the keys it always had; location_status and candidates are
    added when they apply (_located). These are the card's statements: whether a quote is in its chunk
    is not looked up here."""
    facts: list[dict] = []

    def add(field, text, anchors=(), *, own=False, part=False):
        text = _clean(text)
        if not text:
            return
        facts.append({'id': f'P{number}.{len(facts) + 1}', 'field': field, 'text': text,
                      **_located(anchors, chunks, own=own, part=part)})

    def anchored(field, text):
        add(field, text, _field_anchors(card, field))

    anchored('research_question', card.get('research_question'))
    for field in LIST_FIELDS[:2]:
        anchored(field, card.get(field))
    for context in card.get('comparison_context') or []:
        if isinstance(context, dict):
            parts = []
            for key, label in CONTEXT_PARTS:
                value = _clean(context.get(key))
                if value:
                    parts.append(f'{label}：{value}')
            add('comparison_context', '；'.join(parts))
    for item in card.get('key_data') or []:
        if not isinstance(item, dict):
            continue
        value, unit = _clean(item.get('value')), _clean(item.get('unit'))
        if unit and unit != 'unitless' and not value.endswith(unit):
            value += unit if unit == '%' else ' ' + unit
        extra = '；'.join(part for part in (_given(item.get('sample')), _given(item.get('stat'))) if part)
        add('key_data', f"{_clean(item.get('metric'))}：{value}" + (f'（{extra}）' if extra else ''),
            [item], own=True)
    anchored('key_results', card.get('key_results'))
    anchored('author_conclusion', card.get('author_conclusion'))
    # Each condition is a fact of its own; the field's anchors are a place for one of them only when it is the only one.
    conditions = card.get('boundary_conditions') or []
    for condition in conditions:
        add('boundary_conditions', condition, _field_anchors(card, 'boundary_conditions'), part=len(conditions) > 1)
    outlook = card.get('author_limitations_outlook') or {}
    for block, field in (('limitations', 'limitation'), ('outlook', 'outlook')):
        for item in outlook.get(block) or []:
            if isinstance(item, dict):
                add(field, item.get('quote') or item.get('text'), [item], own=True)
            else:
                add(field, item)
    return facts


def reachable(record: dict) -> bool:
    """Whether the file of a core_artifacts() record can be read now: its storage location may be offline."""
    storage = record['row'].get('storage')
    return storage is None or storage['online']


def papers(core_artifacts: dict[str, dict], resolve, only=None) -> list[dict]:
    """One sheet per processed paper whose card is admitted (active) and can be read now, oldest job first.
    resolve(artifact_id) gives a product's file; only limits it to those job ids (a comparison group).
    Each sheet names the paper's library files and hashes as memo.library_add takes them.
    """
    by_job: dict[str, dict[str, str]] = {}
    for artifact_id, record in core_artifacts.items():
        if reachable(record):
            by_job.setdefault(record['job_id'], {})[record['artifact_kind']] = artifact_id
    sheets = []
    for job_id, products in sorted(by_job.items()):
        card_id = products.get('CORE_CARD')
        if not card_id or only is not None and job_id not in only:
            continue
        card = card_fields(resolve(card_id))
        # Only admitted cards, as in retrieval: a pending card has not passed review, a quarantined one
        # was taken out of use.
        if card.get('review_status', 'active') != 'active':
            continue
        chunks_id = products.get('CORE_CHUNKS')
        chunks = chunk_texts(resolve(chunks_id) if chunks_id else None)
        number = len(sheets) + 1
        facts = sheet(number, card, chunks)
        if not facts:
            continue
        title = _clean(card.get('title')) or core_artifacts[card_id]['row'].get('display_name') or job_id
        sheets.append({'paper': f'P{number}', 'title': title, 'job_id': job_id, 'card_artifact_id': card_id,
                       'card_sha256': core_artifacts[card_id].get('content_sha256'),
                       'library_files': [{'id': products[kind], 'content_hash': core_artifacts[products[kind]]['content_sha256']}
                                         for kind in LIBRARY_FILES if kind in products],
                       'facts': facts, 'chunks': chunks})
    return sheets


def fact_key(paper: dict, fact: dict) -> str:
    """A fact's identity across runs: the same card statement keeps its key while the card is unchanged."""
    return sha({'card': paper['card_sha256'], 'field': fact['field'], 'text': fact['text']})[:20]
