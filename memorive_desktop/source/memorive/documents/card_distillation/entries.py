"""A card's entries: each part of a card a person can cite on its own, read from the card's bytes as the card wrote
them, before anything is folded for display.

An entry is the research question, the main findings or the authors' conclusion as a whole; one item of the object
of study, the method or the conditions (a card from before these were lists has the whole text as one entry); one
key number with its metric, value, unit and the sample and stat lines as written; one comparison with its object,
conditions and groups (an older card's single comparison object is one); one limitation; one outlook. Terms and
citations are no entries. Each entry keeps
- field_path: where it stands in the card, as a JSON Pointer ("/key_data/3"). It places the entry within this one
  card and gives back the card's order; it is no identity across cards (documents/library/card_versions.py gives
  entries their persistent ids);
- raw_value: the value exactly as the card has it (a comparison's without its anchors and what the review wrote
  on it);
- anchors: every place the card names for it, in the card's order. anchor_id is the JSON Pointer of the anchor
  itself in the card, so two quotes from one passage stay two anchors. scope says what the anchor is for: "entry"
  (a key number's, limitation's or outlook's own quote and passage; from v7 also the anchors a list field names for
  one of its items and a comparison's own), "field" (anchors that stand for the whole field: an item of a list field
  gets those that name no item when none names it, so an item of a card before v7 gets all of its field's) or
  "card" (v1 cards: one place for the whole card). Which anchors are an item's is card.item_anchor_positions, the
  rule the review checks the item by. A comparison of a card before v7 has none;
- status: needs_review (what distillation asked the review to look at; key numbers only) and credibility (what the
  review found), side by side as written, as both can be set at once. A key number has its own credibility, and
  so has a comparison the review checked; an entry of a content field has its field's (field_credibility), each
  item of a list the same; a limitation or outlook has none, read as unknown, as is any a card does not have.
ENTRY_PROJECTION_VERSION changes whenever this shape does. The card versions of a paper keep the entries with the
projection version they were read with (documents/library/card_versions.py), so an index built from entries of an
older shape is built again. The v7 rules above read only what v7 cards write, so a card before v7 gives the same
entries as before them and the version stays.

The library's card view and an Agent's card text (reading.py) read the card and the fields' anchors through
card_fields and field_anchors here. Reads cards of every shape (config.py: v1 to v7), as Markdown or as the same
fields in JSON. Nothing is written.
"""
from __future__ import annotations

import copy
import datetime
import json

import yaml

from memorive.documents.card_distillation.card import CONTENT_FIELDS, CRED_UNKNOWN, detect_card_lang, item_anchor_positions
from memorive.documents.front_matter import split_front_matter

ENTRY_PROJECTION_VERSION = 1
# What a comparison carries besides its parts: its own anchors (v7) and what the card review found.
COMPARISON_STATE = ('anchors', 'credibility', 'credibility_note', 'danger')
# The kind of entry each content field gives.
FIELD_KINDS = {'research_question': 'question', 'research_object': 'object', 'method': 'method',
               'key_results': 'result', 'author_conclusion': 'conclusion', 'boundary_conditions': 'boundary'}
# The card's own state, kept with its entries as written.
CARD_STATE = ('completion_status', 'review_status', 'is_derived', 'data_ownership', 'distill_model', 'distilled_at')


def card_fields(raw, *, as_json=False):
    """The fields of a card file's bytes, or None for a file that is no card: one whose front matter (or, with
    as_json, whose JSON object) has none of the six content fields."""
    text = raw.decode('utf-8-sig', errors='replace')
    if as_json and text.lstrip().startswith('{'):
        try:
            fields = json.loads(text)
        except ValueError:
            return None
    else:
        parts = split_front_matter(text)
        try:
            fields = yaml.safe_load(parts[1]) if parts else None
        except yaml.YAMLError:
            return None
    if not isinstance(fields, dict) or not set(CONTENT_FIELDS) & fields.keys():
        return None
    return fields


def field_anchors(fields):
    """Each content field's anchors, from every shape of source_anchor: [{anchor_id, scope, chunk_id, quote,
    section_page}] by field name; a field the card anchors nowhere is left out."""
    anchor = fields.get('source_anchor') if isinstance(fields.get('source_anchor'), dict) else {}
    by_field = anchor.get('by_field') if isinstance(anchor.get('by_field'), dict) else {}
    found = {}
    for name in CONTENT_FIELDS:
        value = by_field.get(name)
        at = '/source_anchor/by_field/' + name
        if isinstance(value, list):        # v4 on: a list of anchors
            found[name] = [_anchor(a, f'{at}/{i}', 'field') for i, a in enumerate(value) if isinstance(a, dict)]
        elif isinstance(value, dict):      # COMPATIBILITY (兼容): v2, v3 cards: {section_page, chunk_ids}
            chunk_ids = value.get('chunk_ids') if isinstance(value.get('chunk_ids'), list) else []
            found[name] = [_anchor({'chunk_id': c, 'section_page': value.get('section_page')},
                                   f'{at}/chunk_ids/{i}', 'field') for i, c in enumerate(chunk_ids)] or (
                [_anchor({'section_page': value.get('section_page')}, f'{at}/section_page', 'field')]
                if value.get('section_page') else [])
        elif anchor.get('chunk_id') or anchor.get('section_page'):  # COMPATIBILITY (兼容): v1, one anchor for the card
            found[name] = [_anchor({'chunk_id': anchor.get('chunk_id'), 'section_page': anchor.get('section_page')},
                                   '/source_anchor', 'card')]
    return found


def card_entries(raw):
    """The entries of a card file's bytes (Markdown, or the same fields as JSON), in the card's order, with the
    card's own state; None for a file that is no card."""
    fields = card_fields(raw, as_json=True)
    if fields is None:
        return None
    anchors = field_anchors(fields)
    checks = fields.get('field_credibility') if isinstance(fields.get('field_credibility'), dict) else {}
    entries = []

    def add(kind, path, value, own_anchors, status):
        # Items of one field share its check and may share anchors: each entry gets its own copy.
        entries.append({'field_path': path, 'kind': kind, 'raw_value': _json_value(value),
                        'anchors': copy.deepcopy(own_anchors), 'status': copy.deepcopy(status)})

    by_field = (fields.get('source_anchor') or {}).get('by_field') if isinstance(fields.get('source_anchor'), dict) else None
    by_field = by_field if isinstance(by_field, dict) else {}
    for name in CONTENT_FIELDS:
        value = fields.get(name)
        check = checks.get(name) if isinstance(checks.get(name), dict) else None
        status = _status(check)
        path = '/' + name
        if isinstance(value, list):
            for i, item in enumerate(value):
                if not _blank(item):
                    add(FIELD_KINDS[name], f'{path}/{i}', item,
                        _item_anchors(name, anchors.get(name, []), by_field.get(name), i), status)
        elif not _blank(value):            # a list field written as one text by an older card stays whole
            add(FIELD_KINDS[name], path, value, anchors.get(name, []), status)

    for i, item in enumerate(_items(fields.get('key_data'))):
        if isinstance(item, dict) and item:
            path = f'/key_data/{i}'
            add('key_data', path, item, _own_anchor(item, path), _status(
                {'credibility': item.get('credibility'), 'note': item.get('credibility_note'),
                 'danger': item.get('danger')}, needs_review=item.get('needs_review')))

    comparison = fields.get('comparison_context')
    if isinstance(comparison, dict):       # COMPATIBILITY (兼容): an older card's single comparison object
        if comparison:
            add('comparison', '/comparison_context', comparison, [], _status(None))
    else:
        for i, item in enumerate(_items(comparison)):
            if isinstance(item, dict) and item:
                path = f'/comparison_context/{i}'
                own = item.get('anchors') if isinstance(item.get('anchors'), list) else []
                add('comparison', path, {k: v for k, v in item.items() if k not in COMPARISON_STATE},
                    [_anchor(a, f'{path}/anchors/{k}', 'entry') for k, a in enumerate(own) if isinstance(a, dict)],
                    _status({'credibility': item.get('credibility'), 'note': item.get('credibility_note'),
                             'danger': item.get('danger')}))

    aux = fields.get('author_limitations_outlook')
    aux = aux if isinstance(aux, dict) else {}
    for block, kind in (('limitations', 'limitation'), ('outlook', 'outlook')):
        for i, item in enumerate(_items(aux.get(block))):
            path = f'/author_limitations_outlook/{block}/{i}'
            if isinstance(item, dict) and item:
                add(kind, path, item, _own_anchor(item, path), _status(None))
            elif not isinstance(item, dict) and not _blank(item):
                add(kind, path, item, [], _status(None))

    state = {name: _json_value(fields.get(name)) for name in CARD_STATE}
    state['omissions'] = _json_value(fields['omissions']) if isinstance(fields.get('omissions'), list) else []
    return {'projection_version': ENTRY_PROJECTION_VERSION,
            'card_schema_version': _json_value(fields.get('schema_version')),
            'card_language': detect_card_lang(fields.get(name) for name in CONTENT_FIELDS),
            'title': '' if fields.get('title') in (None, '') else str(fields['title']),
            'card': state, 'entries': entries}


def _anchor(source, anchor_id, scope):
    return {'anchor_id': anchor_id, 'scope': scope, 'chunk_id': _text(source.get('chunk_id')),
            'quote': _text(source.get('quote')), 'section_page': _text(source.get('section_page'))}


def _item_anchors(name, read, written, index):
    """The anchors of item `index` of list field `name` (card.item_anchor_positions), with the scope they have for
    it: read is the field's anchors as field_anchors gives them, written its anchors as the card wrote them (an older
    shape of by_field names no item)."""
    if not isinstance(written, list):
        return read
    positions, own = item_anchor_positions(written, index)
    at = {a['anchor_id']: a for a in read}
    ids = (f'/source_anchor/by_field/{name}/{p}' for p in positions)
    return [dict(at[i], scope='entry' if own else 'field') for i in ids if i in at]


def _own_anchor(item, path):
    """The quote and passage a key number, limitation or outlook names for itself, if it names any."""
    if any(_text(item.get(key)) for key in ('chunk_id', 'quote', 'section_page')):
        return [_anchor(item, path, 'entry')]
    return []


def _status(check, *, needs_review=None):
    check = check or {}
    credibility = check.get('credibility')
    return {'needs_review': needs_review if isinstance(needs_review, bool) else None,
            'credibility': str(credibility) if credibility not in (None, '') else CRED_UNKNOWN,
            'credibility_note': _text(check.get('note')), 'danger': _text(check.get('danger'))}


def _text(value):
    # Kept as written: a quote's spaces and line breaks are part of what the card quoted.
    return None if value in (None, '') else str(value)


def _blank(value):
    return value is None or (isinstance(value, str) and not value.strip()) or value in ([], {})


def _items(value):
    return value if isinstance(value, list) else []


def _json_value(value):
    """A value as JSON holds it, so a card read from Markdown and the same card as JSON give the same entries:
    YAML reads a time with seconds as a datetime and a key may be a number."""
    if isinstance(value, dict):
        return {str(k): _json_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(v) for v in value]
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.isoformat()
    return value
