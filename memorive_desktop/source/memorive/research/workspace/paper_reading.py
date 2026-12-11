"""Reading a project's papers by their cards, for an Agent: the papers that fit a query (memo.paper_search), the
entries of the card version the project holds (memo.card_entries), one entry (memo.read_card_entry), where one of
its anchors stands in the paper's text the project holds (memo.read_entry_evidence) and one sentence checked against
that text (memo.check_sentence, sentence_check.py; the companions' connector.check_sentence too). developer_api.py
calls PaperReading.call for a registered client.

A project's papers are its active materials made from a paper, grouped by the paper's source hash (written in
upper case, as jobs record it); their layers are those of library_bridge.MATERIAL_LAYERS. Material of a temporary
conversation is no paper of a project. Card versions are the library's (documents/library/card_versions.py), in the
library folder of the data root the workspace belongs to, where the document worker registers them. The versions a
project holds are the library's answer for the project's card materials (resolve_visible_version), each material
with the job it was added from where it keeps one. Where an anchor stands in the project's text is
entry_evidence.py's.

A search finds passages by words (research_ranking, through the evidence index), which give the order of papers and
of their excerpts; the entries of the cards that hold words of the query are the card entry index's
(card_entry_index.py, built again first when what it is made from changed), each in the version its card is. A
card that is no version the project holds, or no entry is cited from, is searched as text. The search keeps no
record of the query. paper_limit and excerpts_per_paper given hold for one request and change no setting; left out,
they are the project's search preferences (search_preferences.py), which also say the preset the papers are weighed
by and whether recent interests weigh.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
from functools import cached_property
from pathlib import Path

from memorive.documents.library.card_versions import FOLDER, CardVersionDamaged, CardVersions
from memorive.documents.library.product_controller import paper_row_id
from memorive.platform.folders.policy import ProfileFolderManager
from memorive.research.opportunities.facts import CONTEXT_PARTS, EMPTY
from memorive.research.ranking.word_search import words
from memorive.research.workspace.entry_evidence import SEPARATOR, TEXT_LAYERS, EntryEvidence
from memorive.research.workspace.evidence import checking_each_file_once, material_layer, source_document_hash
from memorive.research.workspace.library_bridge import MATERIAL_LAYERS
from memorive.research.workspace.sentence_check import SentenceCheck

METHODS = frozenset({'memo.paper_search', 'memo.card_entries', 'memo.read_card_entry', 'memo.read_entry_evidence',
                     'memo.check_sentence'})
LAYERS = tuple(MATERIAL_LAYERS.values())
# What a hit in a layer other than the card is called in reasons; a card's hit is called by its field.
REASONS = {'original': 'original_text', 'cleaned': 'cleaned', 'analysis': 'analysis'}
LABEL = 'project_included'
EXCERPT_CHARS = 600
# A table's label as a quote writes it, its number whole ('Table 3.1', 'Table S1'), and a cell that is a number, not
# the name of a row.
TABLE_LABEL = re.compile(r'\b(?:Table|Tab\.)\s*S?\d+(?:\.\d+)*[A-Za-z]?|表\s*S?\d+(?:\.\d+)*')
NUMBER = re.compile(r'[-+−]?\d[\d.,]*\s*%?')


class PaperReading:
    def __init__(self, workspace):
        self.ws = workspace

    def call(self, method, p, *, owner):
        """owner: who pages with the cursors given out, the client id."""
        # The schema takes 2.0 as an integer; the slices below do not.
        p = {k: int(v) if k in ('paper_limit', 'excerpts_per_paper', 'limit') else v for k, v in p.items()}
        try:
            if method == 'memo.paper_search':
                return self.paper_search(**p)
            return {'memo.card_entries': self.card_entries, 'memo.read_card_entry': self.read_card_entry,
                    'memo.read_entry_evidence': self.read_entry_evidence,
                    'memo.check_sentence': self.check_sentence}[method](owner=owner, **p)
        except CardVersionDamaged:  # a version's file changed on disk while it was read
            raise ValueError('CARD_VERSION_UNAVAILABLE') from None

    @cached_property
    def versions(self):
        """The library's card versions (LIBRARY/card_versions of the data root this workspace is part of, as the
        document worker and the library open them); None for a workspace of its own."""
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

    def held(self, project, source, cards):
        """The card versions of a paper the project holds: the library's resolve_visible_version for the project's card
        materials, {card_version_id (the latest held), current_state, label, readable_history, matched_by}. Each
        material is given with the job it was added from (None for one added before materials kept it) and its card
        hash in upper case. No card material, or a workspace of its own, holds none."""
        if self.versions is None or not cards:
            return {'card_version_id': None, 'current_state': None, 'label': LABEL, 'readable_history': [],
                    'matched_by': None}
        materials = [{'job_id': card.get('job_id'), 'content_hash': str(card['content_hash']).upper()}
                     for card in cards]
        return self.versions.resolve_visible_version(
            {'kind': 'project', 'project_id': project, 'card_materials': materials}, source)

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
        held = self.held(project, source, layers.get('card', []))
        wanted = (card_version_id or held['card_version_id'] or '').lower()
        if wanted not in {v['card_version_id'].lower() for v in held['readable_history']}:
            raise ValueError('CARD_VERSION_NOT_FOUND')
        state = self._state(source, wanted)
        record = self.versions.read_version(source, wanted) if state == 'available' else None
        return source, layers, wanted, state, record, held

    # -- memo.paper_search --

    def paper_search(self, project, query, artifact_ids=None, paper_limit=None, excerpts_per_paper=None, values=None):
        """Papers that fit the query, best first: excerpts are found by words only (no model, no vectors) and gathered
        by paper before papers are counted, so a paper's other layers take no other paper's place. A paper only the
        entries of its card find comes after those the excerpts find; one with nothing to show is no result.
        values: the search preferences to go by in place of the project's (SearchPreferences.effective), for a preview.
        'preferences' of the answer says the preset and where each value came from ('request' for one given here)."""
        from memorive.research.workspace.search_preferences import FIELDS, SearchPreferences
        preferences = SearchPreferences(self.ws)
        values = values or preferences.effective(project)['values']
        asked = {'paper_limit': paper_limit, 'excerpts_per_paper': excerpts_per_paper}
        request = {field: values[field]['value'] if given is None else given for field, given in asked.items()}
        paper_limit, excerpts_per_paper = request['paper_limit'], request['excerpts_per_paper']
        settled = {'preset': values['preset']['value'],
                   'from': {field: 'request' if asked.get(field) is not None else values[field]['source'] for field in FIELDS}}
        papers = self.papers(project, None if artifact_ids is None else set(artifact_ids))
        of = {a['id']: source for source, layers in papers.items() for group in layers.values() for a in group}
        config = dict(preferences.ranking_config(project, values), embedding_profile_ref=None)
        interests = values['use_recent_interests']['value']

        def find(materials, limit, per_paper):
            return self.ws.index.search(query, project, limit=limit, artifact_ids=sorted(materials),
                                        policy_config=config, record=False, per_document=per_paper,
                                        local=True, interests=interests)['results'] if materials else []

        cards = self._entry_hits(project, query, papers)
        order = []
        for row in find(of, 24, 1):  # the best excerpt of each paper first
            if of[row['artifact_id']] not in order:
                order.append(of[row['artifact_id']])
        searched = len(order)
        order += [source for source, card in cards.items() if card['entries'] and source not in order]
        found, tried = [], 0
        for source in order:
            if len(found) == paper_limit:
                break
            tried += 1
            layers = papers[source]
            rows = find({a['id'] for group in layers.values() for a in group}, 24, excerpts_per_paper)
            paper = self._found(project, query, source, layers, rows, cards.get(source), excerpts_per_paper)
            if paper['excerpts']:
                found.append(paper)
        # 24 papers is all one search gives: there may be more.
        return {'papers': found, 'truncated': tried < len(order) or searched >= 24, 'request': request,
                'preferences': settled, 'gaps': [] if found else ['no_shared_terms']}

    def _entry_hits(self, project, query, papers):
        """{source: {versions: {card material id: version id}, entries: [hit]}} of the papers whose chosen cards are
        versions the card entry index holds: the entries of those versions with words of the query
        (CardEntryIndex.search), best first. Papers are ranked by the order their first entry comes in. A project
        whose index cannot be built now has none: its cards are searched as text."""
        from memorive.research.workspace.card_entry_index import CardEntryIndex, built  # it reads versions here
        index = CardEntryIndex(self.ws)
        build = built(index, project, 'paper_search')
        indexed = {(source, version_id) for source, version_id in (build or {}).get('versions', [])}
        cards, first = {}, {}
        for source, layers in papers.items():
            versions = {card['id']: self.held(project, source, [card])['card_version_id']
                        for card in layers.get('card', [])}
            versions = {card: at for card, at in versions.items() if (source, at) in indexed}
            if versions:
                cards[source] = {'versions': versions, 'entries': []}
        for hit in index.search(project, query, limit=None) if cards else []:
            card = cards.get(hit['source_sha256'])
            if card and hit['card_version_id'] in card['versions'].values():
                card['entries'].append(hit)
                first.setdefault(hit['source_sha256'], len(first))
        return {source: cards[source] for source in sorted(cards, key=lambda source: first.get(source, len(first)))}

    def _found(self, project, query, source, layers, rows, cards, keep):
        """One Paper. A row of the excerpt search in a card the index holds stands for the entry it is in: the entry
        the index found the words in, or, for words the excerpt search reads beside the entry's parts (the material's
        title is in each of its rows), the entry the row is of. The other entries the index found follow the rows."""
        paper_id = paper_row_id(source)
        held = self.held(project, source, layers.get('card', []))
        version_id = held['card_version_id']
        record = self.versions.read_version(source, version_id) if held['current_state'] == 'available' else {}
        entries = record.get('entries', [])
        versions, hits = (cards or {}).get('versions', {}), (cards or {}).get('entries', [])
        of_version = {version_id: entries}
        asked = set(words(query))
        reasons, excerpts, opened, shown, hit_layers = [], [], [], set(), {'card'} if hits else set()

        def reason(word):
            if word not in reasons:
                reasons.append(word)

        def show(row, excerpt):  # the cleaned text and the original say a passage alike: it is given once
            if len(excerpts) < keep and all(excerpt['text'] != e['text'] for e in excerpts):
                excerpts.append(excerpt)
                opened.append(row)

        def entries_of(at):
            if at not in of_version:
                of_version[at] = self._entries(source, at)
            return of_version[at]

        def as_entry(row, at, entry):  # said as the directory says it, not the card's lines
            shown.add((at, entry['entry_id']))
            reason(_field(entry))
            show(row, dict(_excerpt(row, asked), text=summary(entry, layers), card_version_id=at,
                           entry_id=entry['entry_id'], field_path=entry['field_path']))

        for row in rows:
            layer = row['material_layer']
            hit_layers.add(layer)
            at = versions.get(row['artifact_id']) if layer == 'card' and row.get('card_field') else None
            if at:  # a row of an entry: the entry the index found the words in, else the entry the row is of
                place = row['card_field']['value_locator']
                named = [h['entry_id'] for h in hits if h['card_version_id'] == at and _in(place, h['field_path'])]
                entry = next((e for e in entries_of(at) if e['entry_id'] in named), None) or next(
                    (e for e in entries_of(at) if _in(place, e['field_path'])), None)
                if entry is not None:
                    as_entry(row, at, entry)
                    continue
            for word in (_card_reasons(row) if layer == 'card' else [REASONS[layer]]):
                reason(word)
            show(row, _excerpt(row, asked))
        rest = [h for h in hits if (h['card_version_id'], h['entry_id']) not in shown]
        places = self._entry_rows([card for card, at in versions.items()
                                   if at in {h['card_version_id'] for h in rest}]) if rest else {}
        for hit in rest:
            at = hit['card_version_id']
            row = next((r for (card, place), r in places.items() if versions[card] == at
                        and _in(place, hit['field_path'])), None)
            entry = next((e for e in entries_of(at) if e['entry_id'] == hit['entry_id']), None)
            if row is None or entry is None:  # no row of the entry in the excerpt index: the field is named
                reason(_field(hit))
            else:
                as_entry(row, at, entry)
        gaps = []
        if not layers.get('card'):
            gaps.append('no_card')
        elif held['current_state'] != 'available':
            gaps.append('card_unavailable')
        if layers.get('card') and not _has_text(layers):
            gaps.append('card_only')
        next_calls = []
        if entries:
            next_calls.append(_call('memo.card_entries', project=project, paper_id=paper_id, card_version_id=version_id))
        materials = [a for layer in LAYERS for a in layers.get(layer, [])]
        if opened:  # the passage of the first excerpt shown
            first = opened[0]
            next_calls.append(_call('memo.read_evidence', project=project, evidence_id=first['id'], expected_hash=next(
                a['content_hash'] for a in materials if a['id'] == first['artifact_id'])))
        return {'paper_id': paper_id, 'source_sha256': source, 'title': record.get('title') or materials[0]['title'],
                'card': {'card_version_id': version_id, 'label': LABEL, 'current_state': held['current_state'],
                         'completion_status': record.get('card', {}).get('completion_status')}
                if version_id else None,
                'hit_layers': [layer for layer in LAYERS if layer in hit_layers],
                'reasons': reasons, 'excerpts': excerpts,
                'indexed_fields': list(dict.fromkeys(_field(e) for e in entries)), 'gaps': gaps, 'next': next_calls}

    def _entry_rows(self, card_ids):
        """{(card material id, value_locator): row} of the rows the excerpt index made of the cards' entries
        (research_fields.py), with what an excerpt is cut from: an entry the search rows did not give is shown as its
        row, which memo.read_evidence opens."""
        found = {}
        with self.ws.store.read() as db:
            for card in card_ids:
                state = self.ws.store.get('research_field_index', card, db=db) or {}
                for field_id in state.get('field_ids') or []:
                    field = self.ws.store.get('research_field', field_id, db=db)
                    row = db.execute('SELECT id, artifact_id, text, page, line_start FROM chunks WHERE id=?',
                                     (field_id,)).fetchone()
                    if field and row:
                        found.setdefault((card, field['value_locator']), dict(row, material_layer='card'))
        return found

    def _entries(self, source, version_id):
        """The entries of a version the project holds; none when it cannot be read now."""
        try:
            self.versions.card_snapshot(source, version_id)
            return self.versions.read_version(source, version_id).get('entries', [])
        except CardVersionDamaged:
            return []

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
                                    'summary': summary(e, layers),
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
        """(locations, materials read): entry_evidence.py's EntryLocations of the anchor, without project_id (the
        request names it)."""
        locations, read = EntryEvidence(self.ws.index).locate(project, record, entry, anchor, layers)
        return [{k: v for k, v in place.items() if k != 'project_id'} for place in locations], read

    # -- memo.check_sentence --

    def check_sentence(self, project, sentence, evidence_ids=None, paper_id=None, *, owner=None):
        """One sentence checked against the paper's text the project holds (sentence_check.py): read in the materials of
        the excerpts it cites first, then in the text of their papers and of paper_id. read_scope: the excerpts cited
        that were read, those that cannot be read now (gone, changed, or not the reader's to read) and the materials
        read. gaps: no_value (the sentence states no value), nothing_cited (no excerpt read and no paper named),
        card_only (no text of the paper in the project to read). open: the calls that read each excerpt named."""
        cited, unavailable, materials = [], [], {}
        with self.ws.store.read() as db, checking_each_file_once():
            for evidence_id in dict.fromkeys(evidence_ids or ()):
                try:
                    row = self.ws.index.read(evidence_id, project, db=db)
                except (OSError, ValueError):  # gone, changed, or not the reader's to read
                    unavailable.append(evidence_id)
                    continue
                cited.append(evidence_id)
                materials.setdefault(row['artifact_id'], self.ws.store.get('artifact', row['artifact_id'], db=db))
        sources = [source.upper() for source in map(source_document_hash, materials.values()) if source]
        if paper_id:
            sources.append(self._paper(project, paper_id)[0])
        papers = self.papers(project)
        text = [m for m in materials.values() if _value_text(m)]
        for source in dict.fromkeys(sources):
            text += [m for layer in TEXT_LAYERS for m in papers.get(source, {}).get(layer, []) if m['id'] not in materials]
        checked = SentenceCheck(self.ws.index).check(project, sentence, cited, text)
        gaps = ['no_value'] * (not checked['values']) + (
            ['nothing_cited'] if not materials and not paper_id else ['card_only'] if not text else [])
        named = [p for v in checked['values'] for p in (*v['places'], *v['named_cells'],
                                                         *(i for d in v['derived'] for i in d['inputs']))]
        opened = {p['evidence_id']: _call('memo.read_evidence', project=project, evidence_id=p['evidence_id'],
                                          expected_hash=p['content_hash']) for p in named}
        return dict(checked, sentence=sentence, read_scope=dict(checked['read_scope'], cited=cited, unavailable=unavailable),
                    gaps=gaps, open=list(opened.values()))


def summary(entry, layers):
    """An entry in one line of the directory, in no language of its own (a page puts its own labels by field_path): a
    text as the card wrote it; a key number as 'metric: value unit', after the table and row of its value, which tell
    apart the numbers of one value: with the paper's text, where the evidence names them ('Table 3 · ResNet-152 ·
    top-5 error: 5.71%'); with only the card, as its own quote says them (quoted_place); a comparison as 'object: … | condition: …' with the keys of facts.py's CONTEXT_PARTS in their order, empty parts left
    out; items of a list joined by '; '; at most 200 code points."""
    kind, value = entry['kind'], entry['raw_value']
    if kind == 'key_data' and isinstance(value, dict):
        unit = _plain(value.get('unit'))
        text = f"{_plain(value.get('metric'))}: {_plain(value.get('value'))}"
        if unit and unit != 'unitless':
            text += unit if unit == '%' else ' ' + unit
        # The evidence, and so the table and row worked out from the text, only with the text in the project.
        cell = next((place for place in _evidence(entry, layers) if _plain(place.get('table'))), None)
        place = (_plain(cell['table']), _plain(cell.get('row_name'))) if cell else () if _has_text(layers) else (
            quoted_place(entry))
        text = ' · '.join(part for part in (*place, text) if part)
    elif kind == 'comparison' and isinstance(value, dict):
        text = ' | '.join(f'{key}: {_plain(value.get(key))}' for key, _label in CONTEXT_PARTS if _plain(value.get(key)))
    elif isinstance(value, dict):  # a limitation or an outlook
        text = _plain(value.get('text')) or _plain(value.get('quote'))
    elif isinstance(value, str):
        text = value
    else:
        text = _plain(value)
    return text[:200]


def quoted_place(entry):
    """(table, row) of a key number as the card's own quote says them, with nothing of the paper's text. The table
    where the quote names one table: of a quote that names two, neither is said to hold the number. The row where
    one line of the quote is a table row with the number in a cell after its first, which names the row, as
    '| ResNet-34 B | 21.84 | 5.71 |' does: a header, a separator line or another row of the quote is not the
    number's, and a number on no line or on two names no row. () when it says neither."""
    value = entry.get('raw_value')
    value = _plain(value.get('value')) if isinstance(value, dict) else ''
    number = re.compile(r'(?<![\d.])' + re.escape(value) + r'(?!\d)') if value else None
    for anchor in entry['anchors']:
        quote = str(anchor.get('quote') or '')
        tables = {' '.join(label.split()) for label in TABLE_LABEL.findall(quote)}
        rows = []
        for line in quote.splitlines():
            line = line.strip()
            if line.startswith('|') and not SEPARATOR.fullmatch(line):
                cells = [cell.strip() for cell in line.strip('|').split('|')]
                if number and any(number.search(cell) for cell in cells[1:]):
                    rows.append(cells[0])
        table = tables.pop() if len(tables) == 1 else ''
        row = rows[0] if len(rows) == 1 and rows[0] and not NUMBER.fullmatch(rows[0]) else ''
        if table or row:
            return (table, row)
    return ()


def _value_text(material):
    """Whether a value is read in a material: the paper's text or another text cited, not a card, an analysis, confirmed
    knowledge, or a note, an annotation or a bibliography of the reader's own."""
    binding = material.get('source_binding') or {}
    return (material_layer(material) not in {'card', 'analysis', 'confirmed_knowledge'} and not binding.get('note_key')
            and binding.get('material') not in {'annotation', 'bibliography'})


def _plain(value):
    if isinstance(value, list):
        return '; '.join(part for part in (_plain(v) for v in value) if part)
    text = '' if value is None else str(value).strip()
    return '' if text in EMPTY else text


def _field(entry):
    return entry['field_path'].split('/')[1]


def _card_reasons(row):
    """The card field a hit in a card is in; 'card' for a hit in the card's text, which no entry is cited from."""
    return [row['card_field']['field_path'].split('/')[0]] if row.get('card_field') else ['card']


def _in(place, field_path):
    """Whether a card's field row at place (research_fields.py's value_locator) is of the entry at field_path: a row
    of a Markdown card is one entry, a row of a JSON card one part of one."""
    return place == field_path or place.startswith(field_path + '/')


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
