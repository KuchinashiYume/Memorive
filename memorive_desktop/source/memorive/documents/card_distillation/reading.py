"""A card as a person reads it: the research question, the main findings, the key numbers with what was measured
and under which conditions, and the limitations, each with where in the paper it comes from. The library's card
view on the desktop (documents/library/card_reading.py) and the card text an Agent or a connected app gets
(research/workspace/connected_notes.py) are both made from card_view, so a finding shows the same card version and
the same place in both.

Places come from the paper's Chunks.jsonl (places): a key_data entry names only its chunk, whose page and section
are looked up there. A place is "exact" when the card quotes the passage it took the words from, a "candidate" when
the field was only drawn from that passage as a whole, and "unlocated" when the chunk is not among the paper's
chunks. A table passage carries the captions of the passages right before and after it: which of them is its own
is not decided here (a caption can stand above or below its table).

Reads cards of every shape (config.py: v1 to v6); a part a card does not have stays empty. Nothing is written.
"""
from __future__ import annotations

import hashlib
import re

import yaml

from memorive.documents.card_distillation.card import (
    CONTENT_FIELDS, CRED_UNKNOWN, KEY_DATA_SAMPLE_SLOTS, KEY_DATA_STAT_SLOTS, _KEY_DATA_LABELS)
from memorive.documents.front_matter import split_front_matter

# What the view shows above the fold, in the order shown, and what it keeps for the "more" part.
FIRST_FIELDS = ('research_question', 'key_results')
MORE_FIELDS = ('research_object', 'method', 'author_conclusion')
# The card's own bookkeeping, shown folded as it is written.
MACHINE_FIELDS = ('field_credibility', 'completion_status', 'omissions', 'review_status', 'is_derived',
                  'data_ownership', 'schema_version', 'distill_model', 'distilled_at', 'source_anchor')
_CAPTION = re.compile(r'\s*(?:table|tab\.|表)\s*[A-Za-z]?\d', re.I)
CAPTION_CHARS = 200
_NOT_GIVEN = {language['not_given'].casefold() for language in _KEY_DATA_LABELS.values()}


def places(rows, *, with_text=False):
    """The place of each chunk of a paper, by chunk id, from its Chunks.jsonl rows in file order: page, section,
    kind of passage and, for a table, the captions right before and after it. with_text adds the passage itself
    (the desktop shows it when a source is opened; an Agent's card text has no room for it)."""
    rows = [r for r in rows if isinstance(r, dict) and r.get('chunk_id')]
    found = {}
    for index, row in enumerate(rows):
        place = {'page_start': row.get('page_start'), 'page_end': row.get('page_end'),
                 'section': str(row.get('section_path') or '').strip() or None, 'kind': row.get('block_type') or None}
        if row.get('block_type') == 'table':
            place['captions'] = [{'side': side, 'text': str(other.get('text') or '').strip()[:CAPTION_CHARS]}
                                 for side, other in (('before', rows[index - 1] if index else None),
                                                     ('after', rows[index + 1] if index + 1 < len(rows) else None))
                                 if other and _CAPTION.match(str(other.get('text') or ''))]
        if with_text:
            place['text'] = str(row.get('text') or '')
        found[str(row['chunk_id'])] = place
    return found


def card_view(card, chunk_places=None):
    """The view of a card file's bytes, or None for a file that is no card. chunk_places is places() of the same
    paper; without it every place keeps only what the card itself wrote (section_page of a field's anchor)."""
    text = card.decode('utf-8-sig', errors='replace')
    parts = split_front_matter(text)
    try:
        fields = yaml.safe_load(parts[1]) if parts else None
    except yaml.YAMLError:
        return None
    if not isinstance(fields, dict) or not set(CONTENT_FIELDS) & fields.keys():
        return None
    known = chunk_places or {}
    checks = fields.get('field_credibility') if isinstance(fields.get('field_credibility'), dict) else {}
    anchors = _field_anchors(fields)

    def field(name):
        value = fields.get(name)
        items = [str(v) for v in value if str(v).strip()] if isinstance(value, list) else (
            [str(value)] if value not in (None, '') and str(value).strip() else [])
        check = checks.get(name) if isinstance(checks.get(name), dict) else {}
        sources = [_place(a, known) for a in anchors.get(name, [])]
        # A passage the field quotes is shown once, as exact, before the passages it was only drawn from.
        quoted = {s['chunk_id'] for s in sources if s['state'] == 'exact'}
        sources = [s for s in sources if s['state'] == 'exact'] + [
            s for s in sources if s['state'] != 'exact' and (s['chunk_id'] not in quoted or not s['chunk_id'])]
        return {'field': name, 'items': items, 'list': isinstance(value, list),
                'checked': str(check.get('credibility') or CRED_UNKNOWN), 'check_note': check.get('note'),
                'sources': list({(s['chunk_id'] or s.get('label'), s['state']): s for s in sources}.values())}

    aux = fields.get('author_limitations_outlook')
    aux = aux if isinstance(aux, dict) else {}
    view = {
        'version': {'sha256': hashlib.sha256(card).hexdigest().upper(),
                    'made_at': _plain(fields.get('distilled_at')), 'model': _plain(fields.get('distill_model')),
                    'schema': _plain(fields.get('schema_version')), 'review': _plain(fields.get('review_status')),
                    'completion': _plain(fields.get('completion_status'))},
        'title': _plain(fields.get('title')),
        'question': field('research_question'),
        'findings': field('key_results'),
        'numbers': [_number(entry, known) for entry in fields.get('key_data') or [] if isinstance(entry, dict)],
        'limitations': [_quoted(entry, known) for entry in aux.get('limitations') or []],
        'conditions': field('boundary_conditions'),
        'more': [field(name) for name in MORE_FIELDS],
        'outlook': [_quoted(entry, known) for entry in aux.get('outlook') or []],
        'comparisons': [{k: [str(x) for x in v] if isinstance(v, list) else _plain(v)
                         for k, v in entry.items() if not _missing(v)}
                        for entry in fields.get('comparison_context') or [] if isinstance(entry, dict)],
        'machine': {name: fields[name] for name in MACHINE_FIELDS if name in fields},
        'chunks_known': bool(known),
    }
    # The passages the places point at, once each (with_text places only).
    view['passages'] = {cid: known[cid]['text'] for cid in sorted(_chunks_of(view)) if 'text' in known.get(cid, {})}
    return view


def cited_places(card, rows):
    """places() of only the chunks a card cites, without their text: what an Agent's card text needs, kept with
    the card's result (research/workspace/desktop_connections.py job_results). A chunk the model cited that is not
    among the passages is left out: its place reads 'not located yet', as on the desktop."""
    known = places(rows)
    view = card_view(card, known)
    return {cid: known[cid] for cid in set(_chunks_of(view)) if cid in known} if view else {}


def _missing(value):
    return value in (None, '', []) or str(value).strip().casefold() in _NOT_GIVEN


def _plain(value):
    # YAML reads a time with seconds as a datetime and a version as a number; the view shows what was written.
    return None if value in (None, '') else str(value)


def _field_anchors(fields):
    """Each field's anchors as [{chunk_id, quote, section_page}], from every shape of by_field."""
    anchor = fields.get('source_anchor') if isinstance(fields.get('source_anchor'), dict) else {}
    by_field = anchor.get('by_field') if isinstance(anchor.get('by_field'), dict) else {}
    found = {}
    for name in CONTENT_FIELDS:
        value = by_field.get(name)
        if isinstance(value, list):        # v4 on: a list of anchors
            found[name] = [a for a in value if isinstance(a, dict)]
        elif isinstance(value, dict):      # COMPATIBILITY (兼容): v2, v3 cards: {section_page, chunk_ids}
            found[name] = [{'chunk_id': c, 'quote': None, 'section_page': value.get('section_page')}
                           for c in value.get('chunk_ids') or []] or (
                [{'chunk_id': None, 'quote': None, 'section_page': value.get('section_page')}]
                if value.get('section_page') else [])
        elif anchor.get('chunk_id') or anchor.get('section_page'):  # COMPATIBILITY (兼容): v1, one anchor for the card
            found[name] = [{'chunk_id': anchor.get('chunk_id'), 'quote': None,
                            'section_page': anchor.get('section_page')}]
    return found


def _place(anchor, known, *, exact=None):
    chunk = str(anchor.get('chunk_id') or '') or None
    quote = str(anchor.get('quote') or '').strip() or None
    meta = known.get(chunk) if chunk else None
    place = {'chunk_id': chunk, 'chunk': chunk.rsplit('#', 1)[-1] if chunk else None, 'quote': quote,
             'state': 'unlocated'}
    if meta:
        place.update({k: v for k, v in meta.items() if k != 'text'})
        place['state'] = 'exact' if (exact if exact is not None else quote) else 'candidate'
    elif anchor.get('section_page'):
        # Not among the paper's chunks (or they could not be read): the card's own words for the place.
        place['label'] = str(anchor['section_page'])
        place['state'] = 'candidate'
    return place


def _chunks_of(value):
    if isinstance(value, dict):
        if value.get('state') and value.get('chunk_id'):
            yield value['chunk_id']
        for inner in value.values():
            yield from _chunks_of(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _chunks_of(inner)


def _quoted(entry, known):
    if isinstance(entry, dict):
        return {'text': str(entry.get('quote') or entry.get('text') or ''),
                'source': _place(entry, known, exact=bool(entry.get('quote')))}
    return {'text': str(entry), 'source': _place({}, known)}


def _slots(text, slots):
    """The labelled parts of a key_data sample or stat line ("label: value | label: value"), by slot; the
    labels are the card language's (card.py). A part that says "not given" is left out; a line of another
    form comes back whole under "text"."""
    labels = {}
    for language in _KEY_DATA_LABELS.values():
        for slot in slots:
            labels[language[slot].casefold()] = slot
    found, rest = {}, []
    for part in str(text or '').split('|'):
        name, colon, value = part.partition(':') if ':' in part else part.partition('：')
        slot = labels.get(name.strip().casefold()) if colon else None
        value = value.strip()
        if slot and value and value.casefold() not in _NOT_GIVEN:
            found[slot] = value
        elif not slot and part.strip() and part.strip().casefold() not in _NOT_GIVEN:
            rest.append(part.strip())
    if rest:
        found['text'] = ' | '.join(rest)
    return found


def _number(entry, known):
    return {'metric': _plain(entry.get('metric')), 'value': _plain(entry.get('value')),
            'unit': _plain(entry.get('unit')),
            'sample': _slots(entry.get('sample'), KEY_DATA_SAMPLE_SLOTS),
            'stat': _slots(entry.get('stat'), KEY_DATA_STAT_SLOTS),
            'checked': str(entry.get('credibility') or CRED_UNKNOWN), 'check_note': entry.get('credibility_note'),
            'source': _place(entry, known, exact=bool(entry.get('quote')))}
