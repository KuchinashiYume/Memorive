"""Reading a project's papers by their cards, the same for an Agent and the window: the papers that fit a query
(memo.paper_search), the entries of the card version the project holds (memo.card_entries), one entry
(memo.read_card_entry) and where one of its anchors stands in the paper's text the project holds
(memo.read_entry_evidence). developer_api.py calls PaperReading.call for a registered client, ResearchWorkspace.call
for the window's research page; the answers have one shape.

A project's papers are its active materials made from a paper, grouped by the paper's source hash (written in
upper case, as jobs record it); their layers are those of library_bridge.MATERIAL_LAYERS. Material of a temporary
conversation is no paper of a project. Card versions are the library's (documents/library/card_versions.py), in the
library folder of the data root the workspace belongs to. The search keeps no record of the query, and paper_limit
and excerpts_per_paper hold for one request: no setting changes.

The preview reads card versions as the library will keep them, before the library registers them and before the
project locates entries itself: held() answers as the library's resolve_visible_version will for a project, and
locate() finds an anchor's quote in the project's text in place of the locating of research/workspace/
entry_evidence.py. Both keep the shape of what they give, so callers get the same answers when they are replaced.
"""
from __future__ import annotations

import base64
import hashlib
import json
from functools import cached_property
from pathlib import Path

from memorive.documents.library.card_versions import FOLDER, CardVersionDamaged, CardVersions
from memorive.documents.library.product_controller import paper_row_id
from memorive.platform.folders.policy import ProfileFolderManager
from memorive.research.opportunities.facts import CONTEXT_PARTS, EMPTY
from memorive.research.ranking.word_search import words
from memorive.research.workspace.evidence import material_layer, source_document_hash
from memorive.research.workspace.library_bridge import MATERIAL_LAYERS

METHODS = frozenset({'memo.paper_search', 'memo.card_entries', 'memo.read_card_entry', 'memo.read_entry_evidence'})
LAYERS = tuple(MATERIAL_LAYERS.values())
# The paper's text an anchor is looked for in, in this order: the cleaned text says it as the passages do.
TEXT_LAYERS = ('cleaned', 'original')
# What a hit in a layer other than the card is called in reasons; a card's hit is called by its field.
REASONS = {'original': 'original_text', 'cleaned': 'cleaned', 'analysis': 'analysis'}
LABEL = 'project_included'
EXCERPT_CHARS = 600


class PaperReading:
    def __init__(self, workspace):
        self.ws = workspace

    def call(self, method, p, *, owner):
        """owner: who pages with the cursors given out, the client id or 'desktop'."""
        # The schema takes 2.0 as an integer; the slices below do not.
        p = {k: int(v) if k in ('paper_limit', 'excerpts_per_paper', 'limit') else v for k, v in p.items()}
        try:
            if method == 'memo.paper_search':
                return self.paper_search(**p)
            return {'memo.card_entries': self.card_entries, 'memo.read_card_entry': self.read_card_entry,
                    'memo.read_entry_evidence': self.read_entry_evidence}[method](owner=owner, **p)
        except CardVersionDamaged:  # a version's file changed on disk while it was read
            raise ValueError('CARD_VERSION_UNAVAILABLE') from None

    @cached_property
    def versions(self):
        """The card versions of the data root this workspace is part of; None for a workspace of its own."""
        workspace = Path(self.ws.store.root)
        try:
            folders = ProfileFolderManager(workspace.parents[1])
            if folders.path_for('WORKSPACE') / 'research_workspace' == workspace:
                return CardVersions(folders.path_for('LIBRARY') / FOLDER)
        except (IndexError, OSError, ValueError):  # no such folders, or a program without the folder policy
            pass
        return None

    def papers(self, project, artifact_ids=None):
        """{source hash: {layer: [material]}} of the project's papers, optionally of the chosen materials only."""
        found = {}
        for artifact in self.ws.store.list('artifact', project):
            source, layer = source_document_hash(artifact), material_layer(artifact)
            if (artifact['state'] == 'active' and not artifact.get('temporary_thread') and source and layer in LAYERS
                    and (artifact_ids is None or artifact['id'] in artifact_ids)):
                found.setdefault(source.upper(), {}).setdefault(layer, []).append(artifact)
        return found

    def held(self, source, cards):
        """The card versions of a paper the project holds, as the library's resolve_visible_version answers for a
        project: {card_version_id, current_state, label, readable_history, matched_by}; card_version_id is the latest
        held. Each card material is one version, found by the card's hash (paper.json's card_sha256) as for a material
        that does not keep the job it came from: of several versions with the same bytes, the one of the lowest
        revision. The other versions are not the project's."""
        none = {'card_version_id': None, 'current_state': None, 'label': LABEL, 'readable_history': [],
                'matched_by': 'card_hash_only'}
        if self.versions is None or not cards:
            return none
        try:
            listed = (self.versions.list_versions(source) or {}).get('versions', [])
        except CardVersionDamaged:
            return dict(none, current_state='missing')
        picked = {}
        for card in cards:
            same = [v for v in listed if str(v.get('card_sha256')).upper() == str(card['content_hash']).upper()]
            if same:
                first = min(same, key=lambda v: v['revision'])
                picked[first['card_version_id']] = first
        held = sorted(picked.values(), key=lambda v: v['revision'])
        if not held:
            return none
        latest = held[-1]['card_version_id']
        return dict(none, card_version_id=latest, current_state=self._state(source, latest),
                    readable_history=[{'card_version_id': v['card_version_id'], 'revision': v['revision']} for v in held])

    def _state(self, source, version_id):
        try:
            self.versions.card_snapshot(source, version_id)
        except CardVersionDamaged:
            return 'missing'
        return 'available'

    def _paper(self, project, paper_id):
        """(source hash, layers) of the paper; one the project does not hold is not found."""
        for source, layers in self.papers(project).items():
            if paper_row_id(source) == paper_id:
                return source, layers
        raise ValueError('PAPER_NOT_FOUND')

    def _version(self, project, paper_id, card_version_id):
        """(source, layers, version id, current_state, record, held()) of the version named, or of the one the project
        holds; record is None when the version cannot be read now. A version the project does not hold is not found."""
        source, layers = self._paper(project, paper_id)
        held = self.held(source, layers.get('card', []))
        wanted = (card_version_id or held['card_version_id'] or '').lower()
        if wanted not in {v['card_version_id'].lower() for v in held['readable_history']}:
            raise ValueError('CARD_VERSION_NOT_FOUND')
        state = self._state(source, wanted)
        record = self.versions.read_version(source, wanted) if state == 'available' else None
        return source, layers, wanted, state, record, held

    # -- memo.paper_search --

    def paper_search(self, project, query, artifact_ids=None, paper_limit=8, excerpts_per_paper=2):
        """Papers that fit the query, best first: excerpts are found by words only (no model, no vectors) and gathered
        by paper before papers are counted, so a paper's other layers take no other paper's place."""
        request = {'paper_limit': paper_limit, 'excerpts_per_paper': excerpts_per_paper}
        papers = self.papers(project, None if artifact_ids is None else set(artifact_ids))
        of = {a['id']: source for source, layers in papers.items() for group in layers.values() for a in group}
        config = dict(self.ws.weights.settings(project)['config'], embedding_profile_ref=None)

        def find(materials, limit, per_paper):
            return self.ws.index.search(query, project, limit=limit, artifact_ids=sorted(materials),
                                        policy_config=config, record=False, per_document=per_paper,
                                        local=True)['results'] if materials else []

        order = []
        for row in find(of, 24, 1):  # the best excerpt of each paper first
            if of[row['artifact_id']] not in order:
                order.append(of[row['artifact_id']])
        found = []
        for source in order[:paper_limit]:
            layers = papers[source]
            rows = find({a['id'] for group in layers.values() for a in group}, 24, excerpts_per_paper)
            found.append(self._found(project, query, source, layers, rows, excerpts_per_paper))
        # 24 papers is all one search gives: there may be more.
        return {'papers': found, 'truncated': len(order) > paper_limit or len(order) >= 24, 'request': request,
                'gaps': [] if order else ['no_shared_terms']}

    def _found(self, project, query, source, layers, rows, keep):
        paper_id = paper_row_id(source)
        held = self.held(source, layers.get('card', []))
        version_id = held['card_version_id']
        record = self.versions.read_version(source, version_id) if held['current_state'] == 'available' else {}
        entries = record.get('entries', [])
        asked = set(words(query))
        reasons = []
        for row in rows:
            layer = row['material_layer']
            for reason in (_card_reasons(row, entries, asked) if layer == 'card' else [REASONS[layer]]):
                if reason not in reasons:
                    reasons.append(reason)
        gaps = []
        if not layers.get('card'):
            gaps.append('no_card')
        elif held['current_state'] != 'available':
            gaps.append('card_unavailable')
        if layers.get('card') and not _has_text(layers):
            gaps.append('card_only')
        excerpts = []
        for row in rows:  # the cleaned text and the original say a passage alike: it is given once
            shown = _excerpt(row, asked)
            hit = _card_hits(row, entries, asked)[:1] if row['material_layer'] == 'card' else []
            if hit:  # a hit in a card is the entry it is in, said as the directory says it, not the card's YAML
                shown.update(text=summary(hit[0]['kind'], hit[0]['raw_value']), entry_id=hit[0]['entry_id'],
                             field_path=hit[0]['field_path'])
            if len(excerpts) < keep and all(shown['text'] != e['text'] for e in excerpts):
                excerpts.append(shown)
        next_calls = []
        if entries:
            next_calls.append(_call('memo.card_entries', project=project, paper_id=paper_id, card_version_id=version_id))
        if rows:
            next_calls.append(_call('memo.read_evidence', project=project, evidence_id=rows[0]['id'],
                                    expected_hash=rows[0]['content_hash']))
        materials = [a for layer in LAYERS for a in layers.get(layer, [])]
        return {'paper_id': paper_id, 'source_sha256': source, 'title': record.get('title') or materials[0]['title'],
                'card': {'card_version_id': version_id, 'label': LABEL, 'current_state': held['current_state']}
                if version_id else None,
                'hit_layers': [layer for layer in LAYERS if any(r['material_layer'] == layer for r in rows)],
                'reasons': reasons, 'excerpts': excerpts,
                'indexed_fields': list(dict.fromkeys(_field(e) for e in entries)), 'gaps': gaps, 'next': next_calls}

    # -- memo.card_entries, memo.read_card_entry --

    def card_entries(self, project, paper_id, card_version_id=None, cursor=None, limit=50, *, owner):
        """The entries of the version, a page at a time; the version the first page names stays the cursor's."""
        offset = 0
        if cursor is not None:
            self._paper(project, paper_id)  # a paper taken out of the project is not found, cursor or not
            at = _read_cursor(cursor)
            if at[:3] != [owner, project, paper_id] or card_version_id and card_version_id.lower() != at[3]:
                raise ValueError('CURSOR_INVALID')
            card_version_id, offset = at[3], at[4]
        _source, layers, version_id, state, record, _held = self._version(project, paper_id, card_version_id)
        head = {'paper_id': paper_id, 'card_version_id': version_id, 'label': LABEL, 'current_state': state}
        if record is None:
            return dict(head, entries=[], next_cursor=None)
        listed = record['entries']
        more = offset + limit < len(listed)
        return dict(head, entries=[{'entry_id': e['entry_id'], 'kind': e['kind'], 'field_path': e['field_path'],
                                    'summary': summary(e['kind'], e['raw_value']),
                                    'credibility': e['status']['credibility'], 'needs_review': e['status']['needs_review'],
                                    'evidence_count': len(_evidence(e, layers))} for e in listed[offset:offset + limit]],
                    next_cursor=_cursor([owner, project, paper_id, version_id, offset + limit]) if more else None)

    def _entry(self, project, paper_id, card_version_id, entry_id):
        source, layers, version_id, state, record, held = self._version(project, paper_id, card_version_id)
        if record is None:
            raise ValueError('CARD_VERSION_UNAVAILABLE')
        entry = next((e for e in record['entries'] if e['entry_id'] == entry_id), None)
        if entry is None:
            raise ValueError('ENTRY_NOT_FOUND')
        ref = {'paper_id': paper_id, 'card_version_id': version_id, 'entry_id': entry_id}
        return ref, record, entry, layers, {v['card_version_id'] for v in held['readable_history']}

    def read_card_entry(self, project, paper_id, card_version_id, entry_id, *, owner):
        """One entry as the card wrote it. Its lineage names only versions the project holds; its evidence, worked out
        from the paper's text when the version was registered, only with that text in the project."""
        ref, record, entry, layers, held = self._entry(project, paper_id, card_version_id, entry_id)
        anchors = [{k: a[k] for k in ('anchor_id', 'scope', 'quote', 'section_page')} for a in entry['anchors']]
        return {'ref': ref, 'source_sha256': record['source_sha256'], 'kind': entry['kind'],
                'field_path': entry['field_path'], 'raw_value': entry['raw_value'], 'status': entry['status'],
                'anchors': anchors, 'evidence': _evidence(entry, layers),
                'lineage': _lineage(entry.get('lineage'), held, with_evidence=_has_text(layers)),
                'gaps': [] if anchors else ['no_anchor'],
                'next': [_call('memo.read_entry_evidence', project=project, **ref, anchor_id=a['anchor_id'])
                         for a in anchors]}

    # -- memo.read_entry_evidence --

    def read_entry_evidence(self, project, paper_id, card_version_id, entry_id, anchor_id, *, owner):
        """Where the anchor stands in the paper's text the project holds. With only the card in the project, the
        card's own quote and nothing of the paper: no place, and no count of places."""
        ref, record, entry, layers, _held = self._entry(project, paper_id, card_version_id, entry_id)
        anchor = next((a for a in entry['anchors'] if a['anchor_id'] == anchor_id), None)
        if anchor is None:
            raise ValueError('ANCHOR_NOT_FOUND')
        cards = [a['id'] for a in layers.get('card', [])]
        said = {'ref': ref, 'anchor_id': anchor_id, 'card_quote': anchor['quote']}
        if not _has_text(layers):
            return dict(said, original_read=False, locations=[], read_scope={'materials': cards}, gaps=['card_only'], open=[])
        locations, read = self.locate(project, record, entry, anchor, layers)
        opened = {}
        for place in locations:
            if place['evidence_id'] and place['evidence_id'] not in opened:
                opened[place['evidence_id']] = _call('memo.read_evidence', project=project, evidence_id=place['evidence_id'],
                                                     expected_hash=place['content_hash'])
        gaps = [] if locations else ['not_located' if anchor['quote'] else 'no_quote']
        return dict(said, original_read=bool(read), locations=locations, read_scope={'materials': cards + read},
                    gaps=gaps, open=list(opened.values()))

    def locate(self, project, record, entry, anchor, layers):
        """(locations, materials read): the places of the anchor's quote in the first text layer that has it, as
        entry_evidence.py's EntryLocation without project_id. One place is located as far as the version's own
        evidence for the anchor says (table, row, column, condition); several are candidates, narrowed to the row the
        evidence names when it names one. An anchor with no quote reads nothing, and a material that cannot be read
        now is no material read."""
        quote = anchor['quote']
        held = next((e for e in entry.get('evidence') or [] if e.get('anchor_id') == anchor['anchor_id']), {})
        read, unavailable = [], []
        if not quote:
            return [], read
        for layer in TEXT_LAYERS:
            for material in layers.get(layer, []):
                base = {'source_sha256': record['source_sha256'], 'card_version_id': record['card_version_id'],
                        'entry_id': entry['entry_id'], 'anchor_id': anchor['anchor_id'], 'artifact_id': material['id'],
                        'content_hash': material['content_hash'], 'offset_unit': 'unicode_code_point'}
                try:
                    rows = self._excerpts(project, material)
                except (OSError, ValueError):  # the file changed or cannot be read now
                    unavailable.append(dict(base, evidence_id=None, text=None, page=None, ranges=[],
                                            status='source_unavailable', missing=[]))
                    continue
                read.append(material['id'])
                found = [(row, at) for row in rows for at in _occurrences(row['text'], quote)]
                if len(found) > 1 and held.get('row_name'):
                    named = [(row, at) for row, at in found if f"| {held['row_name']} |" in _line(row['text'], at)]
                    found = named or found
                if found:
                    return [dict(base, **_place(row, at, quote, held, entry['kind'], unique=len(found) == 1))
                            for row, at in found], read
        return unavailable, read

    def _excerpts(self, project, material):
        """The excerpts of a material (not its card fields), once its files are checked unchanged."""
        with self.ws.store.read() as db:
            rows = [dict(r) for r in db.execute(
                "SELECT id,text,page,line_start,line_end FROM chunks WHERE artifact_id=? AND project=? AND id NOT LIKE 'evf_%' "
                "ORDER BY page,line_start,id", (material['id'], project))]
            if rows:
                self.ws.index.read(rows[0]['id'], project, db=db)
        return rows


def summary(kind, value):
    """An entry in one line of the directory, in no language of its own (a page puts its own labels by field_path): a
    text as the card wrote it; a key number as 'metric: value unit'; a comparison as 'object: … | condition: …' with
    the keys of facts.py's CONTEXT_PARTS in their order, empty parts left out; items of a list joined by '; '; at
    most 200 code points."""
    if kind == 'key_data' and isinstance(value, dict):
        unit = _plain(value.get('unit'))
        text = f"{_plain(value.get('metric'))}: {_plain(value.get('value'))}"
        if unit and unit != 'unitless':
            text += unit if unit == '%' else ' ' + unit
    elif kind == 'comparison' and isinstance(value, dict):
        text = ' | '.join(f'{key}: {_plain(value.get(key))}' for key, _label in CONTEXT_PARTS if _plain(value.get(key)))
    elif isinstance(value, dict):  # a limitation or an outlook
        text = _plain(value.get('text')) or _plain(value.get('quote'))
    elif isinstance(value, str):
        text = value
    else:
        text = _plain(value)
    return text[:200]


def _plain(value):
    if isinstance(value, list):
        return '; '.join(part for part in (_plain(v) for v in value) if part)
    text = '' if value is None else str(value).strip()
    return '' if text in EMPTY else text


def _leaves(value):
    if isinstance(value, dict):
        return ' '.join(_leaves(v) for v in value.values())
    if isinstance(value, list):
        return ' '.join(_leaves(v) for v in value)
    return '' if value is None else str(value)


def _field(entry):
    return entry['field_path'].split('/')[1]


def _card_reasons(row, entries, asked):
    """The card fields a hit in a card is in: those whose entries, with their quotes, hold a word of the query."""
    if row.get('card_field'):  # a JSON card is searched field by field
        return [row['card_field']['field_path'].split('/')[0]]
    return list(dict.fromkeys(_field(e) for e in _card_hits(row, entries, asked))) or ['card']


def _card_hits(row, entries, asked):
    """The entries a hit in a card is in, those with most words of the query first, then those the hit's excerpt
    says, then in the card's order: the entries of the hit's field for a JSON card, else any whose value or quotes
    hold a word of the query."""
    if row.get('card_field'):
        path = '/' + row['card_field']['field_path'].strip('/')
        entries = [e for e in entries if e['field_path'] == path or e['field_path'].startswith(path + '/')]
    said = set(words(row['text']))
    scored = []
    for n, entry in enumerate(entries):
        own = set(words(_leaves(entry['raw_value']) + ' ' + _leaves([a['quote'] for a in entry['anchors']])))
        if asked & own or row.get('card_field'):
            scored.append((-len(asked & own), -len(said & own), n, entry))
    return [s[3] for s in sorted(scored, key=lambda s: s[:3])]


def _excerpt(row, asked):
    """The paragraph or table around the line of the excerpt with most words of the query."""
    lines = row['text'].split('\n')
    i = max(range(len(lines)), key=lambda n: (len(asked & set(words(lines[n]))), -n))
    low = high = i
    size = len(lines[i])
    while low > 0 and lines[low - 1].strip() and size + len(lines[low - 1]) < EXCERPT_CHARS:
        low -= 1
        size += len(lines[low]) + 1
    while high + 1 < len(lines) and lines[high + 1].strip() and size + len(lines[high + 1]) < EXCERPT_CHARS:
        high += 1
        size += len(lines[high]) + 1
    first = (row.get('line_start') or 1) + low
    return {'evidence_id': row['id'], 'layer': row['material_layer'], 'text': '\n'.join(lines[low:high + 1])[:EXCERPT_CHARS],
            'page': row['page'], 'lines': [first, first + high - low]}


def _occurrences(text, quote):
    at, found = text.find(quote), []
    while at >= 0:
        found.append(at)
        at = text.find(quote, at + 1)
    return found


def _line(text, at):
    start = text.rfind('\n', 0, at) + 1
    end = text.find('\n', at)
    return text[start:] if end < 0 else text[start:end]


def _place(row, at, quote, held, kind, *, unique):
    """A place of the quote at code point `at` of an excerpt. Ranges of the version's evidence inside its quote move
    with it; ranges outside it (a column header, a caption) are the locating's, not this."""
    ranges = [{'start': at, 'end': at + len(quote), 'role': 'quote'}]
    of_quote = next((r for r in held.get('ranges') or [] if r['role'] == 'quote'), None)
    if of_quote and of_quote['end'] - of_quote['start'] == len(quote):
        ranges += [{'start': at + r['start'] - of_quote['start'], 'end': at + r['end'] - of_quote['start'], 'role': r['role']}
                   for r in held['ranges'] if r['role'] != 'quote'
                   and of_quote['start'] <= r['start'] and r['end'] <= of_quote['end']]
    roles = {r['role'] for r in ranges}
    if held.get('table'):
        missing = [k for k in ('row_name', 'col_name', 'condition') if not held.get(k)]
    else:
        missing = ['condition'] if kind == 'key_data' and not held.get('condition') else []
    if not unique:
        status = 'candidate'
    elif held.get('table') and {'value_cell', 'row_header'} <= roles and held.get('col_name'):
        status = 'table_cell_located'
    elif 'condition' in missing:
        status = 'quote_found_condition_pending'
    else:
        status = 'quote_found'
    return {'evidence_id': row['id'], 'text': row['text'], 'page': row['page'], 'ranges': ranges, 'status': status,
            'missing': missing}


def _has_text(layers):
    """Whether the project holds the paper's text, original or cleaned, beside the card."""
    return any(layers.get(layer) for layer in TEXT_LAYERS)


def _evidence(entry, layers):
    """The entry's evidence (pages, tables, rows, conditions, ranges), worked out from the paper's text when the
    version was registered: given only to a project that holds that text."""
    return (entry.get('evidence') or []) if _has_text(layers) else []


def _lineage(lineage, held, *, with_evidence):
    """lineage of an entry with only the versions the project holds: another would tell of versions it does not. Its
    matched pairs evidence of the two versions, and goes with the evidence."""
    if not lineage:
        return lineage
    inherited = lineage.get('inherited_from')
    kept = inherited if inherited and inherited['card_version_id'] in held else None
    return {'inherited_from': kept, 'match_basis': lineage.get('match_basis') if kept else None,
            'matched': lineage.get('matched') or [] if kept and with_evidence else [],
            'candidates': [c for c in lineage.get('candidates') or [] if c['card_version_id'] in held]}


def _call(method, **arguments):
    return {'method': method, 'arguments': arguments}


def _cursor(at):
    raw = json.dumps(at, ensure_ascii=False, separators=(',', ':'))
    return (base64.urlsafe_b64encode(raw.encode('utf-8')).decode('ascii').rstrip('=') + '.'
            + hashlib.sha256(raw.encode('utf-8')).hexdigest()[:16])


def _read_cursor(cursor):
    """[owner, project, paper_id, version id, offset] of a cursor this module gave; anything else is invalid."""
    try:
        body, check = cursor.split('.')
        raw = base64.urlsafe_b64decode(body + '=' * (-len(body) % 4)).decode('utf-8')
        at = json.loads(raw)
        if (hashlib.sha256(raw.encode('utf-8')).hexdigest()[:16] != check or not isinstance(at, list) or len(at) != 5
                or not all(isinstance(v, str) for v in at[:4]) or type(at[4]) is not int or at[4] < 0):
            raise ValueError
    except (ValueError, RecursionError):  # also a bad base64 or JSON, which raise ValueError's kinds, or JSON nested deep
        raise ValueError('CURSOR_INVALID') from None
    return at
