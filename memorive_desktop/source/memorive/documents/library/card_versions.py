"""The card versions of a paper: each card delivered for one source file, and the entries of each card with ids that
last, so a reference to an entry keeps opening the same version and the same entry after the paper is carded again.

The files are in the library folder of the data root, under card_versions/, one folder per source file named by
the file's SHA-256 in lower case:
  paper.json                   the versions published for the paper, oldest first: revision (the number shown,
                               "version 2"), the job, the card's hash, the parent version, when it was published; and
                               the current version with its card reference, and how and when a person chose it when
                               one did (set_current). It changes only when a version is registered or a person makes
                               another version current, so whether the current card can be read now is worked out
                               when asked (resolve_visible_version), not kept here;
  paper.json.lock              held while a version is registered or made current, by every process
                               (platform/logs/lock.py);
  v/<card_version_id>.json     one version: the exact card (card_ref, as the job's delivery record has it), its
                               parent, the chunks it was made from, the card's schema version, language, title and
                               own state, its entries (documents/card_distillation/entries.py), each with its
                               entry_id, its lineage and its evidence, the parent's entries this version does not
                               keep, and the analyses made from the card;
  v/<card_version_id>.card.md  the card's bytes as they were delivered; their SHA-256 is card_ref's.
A version is read only when paper.json lists it: its own files are written before the list names it, so a
registration cut off before that leaves files nobody reads, and the next registration of the card writes them again.
Source hashes are kept as the job recorded them (upper case) and paper_id is the library row of that hash; only the
folder name and the input of card_version_id use lower case.

card_version_id is the SHA-256 of the card reference (card_version_id below), so one job delivering one card twice
is one version and two jobs are two versions even when their cards read the same. An entry gets its entry_id in
the version it first appears in (new_entry_id); a later version that keeps the entry keeps that id, and only the
stored id is read after that.

The evidence of an entry is one place per anchor, read in the chunks the card was made from (evidence): page,
section, and for a table passage the table and its caption (the condition the table is measured under); code-point
ranges in the passage text of a quote that stands there once, and of a key number's value cell and row name when
the quote is one row of the table. A new version is matched to its parent by this evidence (lineage):
  - a key number keeps its id when it is the only number of each version in the same cell (the same table, row and
    column; the column stands for the metric, whose wording may change), with the same value, unit, sample and
    statistics and a caption on the table; a number outside a table cell gets a new id;
  - a text entry keeps its id when it is the only entry of its field in each version quoting the same passages of
    the paper (page, section and quote, whatever the chunk is numbered): a scalar field, a limitation or an outlook
    with a quote, and from card schema v7 a list item or a comparison quoting its own anchors. Items of a list field
    of an older card share the field's places and its comparisons have none: they get new ids;
  - an entry that keeps no id lists the parent's entries it may correspond to, with the reason (REASONS);
  - the parent's entries no entry keeps are listed in not_extracted.
Another source hash is another paper, with no parent. An analysis made from a card goes to that card's version
(add_analyses) and makes no version.

CardVersions reads these files for the library, the research workspace's index and locating, the desktop and an
Agent, and registers versions: the document worker when a card is delivered, the library for cards made before
versions were kept (product_controller.py register_card_versions), the library for a card an Agent handed back
(agent_cards.py; such a version never becomes current when it is registered). A person makes a version current by
adopting an Agent's card or restoring one from the history (card_current.py); the next card delivered becomes current
as before.
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import datetime
from pathlib import Path

from memorive.documents.card_distillation.entries import ENTRY_PROJECTION_VERSION, card_entries
from memorive.platform.logs.lock import log_lock
from memorive.platform.records.lines import write_atomic
from memorive.platform.windows_paths import windows_io_path

RECORD_SCHEMA_VERSION = 1
FOLDER = 'card_versions'
# The namespace of entry ids (uuid5 of the URL https://memorive.local/ns/card-entry/v1); it never changes.
ENTRY_NAMESPACE = uuid.UUID('21502380-0226-5c76-9af4-d86ad1e65ab4')
CARD_REF_KEYS = ('source_sha256', 'job_id', 'artifact_id', 'sha256')
# Why a new entry may be an entry of the parent version, in the order candidates are listed: the same place with
# another value or other qualifiers, several entries in one place or a place not pinned to one cell, one item made
# two or two made one, the same value in another row, a text that reads alike.
REASONS = ('value_changed', 'condition_changed', 'ambiguous', 'split', 'merge', 'same_value_other_row',
           'text_similar')
# Two texts of one field read alike when this share of their words, at least, is common to both.
TEXT_SIMILAR = 0.5
# What the current version becomes when a version is registered (register).
CURRENT = ('move', 'if_none', 'keep')
REGISTERED_BY = ('delivery', 'legacy_backfill', 'agent_draft')
# How a person made a version current (set_current): an Agent's card adopted, a version restored from the history.
CHOSEN = ('adopted', 'restored')
# In the folder of a job that makes a card (the document worker writes it when the job starts): the version of the
# paper that was current then, the parent of the version the job's card is registered as (kept_parent).
PARENT_FILE = 'card_version_parent.json'
_SHA256 = re.compile(r'^[0-9A-Fa-f]{64}$')
_TABLE_CAPTION = re.compile(r'\s*((?:table|tab\.|表)\s*[A-Za-z]?\d+[A-Za-z]?)[\s.:：．。、-]*', re.I)
_WORDS = re.compile(r'[0-9a-z]+(?:[.\-][0-9a-z]+)*|[^\W_]')


class CardVersionDamaged(Exception):
    """A paper's list or one of its version files on disk that cannot be read as written. code: PAPER_LIST_UNREADABLE,
    VERSION_RECORD_UNREADABLE, VERSION_RECORD_MISMATCH (the file is not the version it is named for),
    CARD_SNAPSHOT_MISSING or CARD_SNAPSHOT_MISMATCH. The other versions of the paper still read."""

    def __init__(self, code, source_sha256, card_version_id=None):
        super().__init__(code)
        self.code = code
        self.source_sha256 = source_sha256
        self.card_version_id = card_version_id


def card_version_id(card_ref):
    """The id of the card version a card reference names: the SHA-256, in lower-case hex, of the reference's four
    keys as canonical JSON, the two hashes in lower case and the job and artifact as written."""
    key = {'source_sha256': str(card_ref['source_sha256']).lower(), 'job_id': card_ref['job_id'],
           'artifact_id': card_ref['artifact_id'], 'sha256': str(card_ref['sha256']).lower()}
    canonical = json.dumps(key, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(canonical.encode('utf-8')).hexdigest()


def new_entry_id(version_id, field_path):
    """The id of an entry that first appears in version version_id at field_path (entries.py)."""
    return str(uuid.uuid5(ENTRY_NAMESPACE, json.dumps([version_id, field_path], ensure_ascii=False,
                                                       separators=(',', ':'))))


def kept_parent(job_folder):
    """What a job kept of its paper's current version when it started (PARENT_FILE): (True, that version's id or
    None), or (False, None) for a job that kept nothing, one started before versions were kept."""
    path = windows_io_path(Path(job_folder) / PARENT_FILE)
    if not path.is_file():
        return False, None
    return True, json.loads(path.read_text(encoding='utf-8'))['parent_card_version_id']


class CardVersions:
    """The card versions under root, the card_versions folder. A hash or id that is not one (a caller outside the
    app may send anything) reads as a paper or version that is not registered."""

    def __init__(self, root):
        self.root = Path(root)

    # -- reading --

    def list_versions(self, source_sha256):
        """paper.json of the paper with this source hash, as written; None when none of its cards is registered."""
        folder = self._folder(source_sha256)
        if folder is None or not windows_io_path(folder / 'paper.json').is_file():
            return None
        paper = self._read_json(folder / 'paper.json', 'PAPER_LIST_UNREADABLE', source_sha256)
        versions = paper.get('versions')
        if (str(paper.get('source_sha256') or '').lower() != folder.name or not isinstance(versions, list)
                or not all(isinstance(v, dict) and _is_sha256(v.get('card_version_id')) for v in versions)):
            raise CardVersionDamaged('PAPER_LIST_UNREADABLE', source_sha256)
        return paper

    def read_version(self, source_sha256, version_id):
        """The version record of version_id; None when the paper's list does not name it."""
        folder = self._listed(source_sha256, version_id)
        if folder is None:
            return None
        version_id = version_id.lower()
        record = self._read_json(folder / 'v' / f'{version_id}.json', 'VERSION_RECORD_UNREADABLE', source_sha256,
                                 version_id)
        card_ref = record.get('card_ref')
        try:
            named = card_version_id(card_ref)
        except (KeyError, TypeError):
            named = None
        if (named != version_id or str(record.get('card_version_id') or '').lower() != version_id
                or str(record.get('source_sha256') or '').lower() != folder.name
                or str(card_ref['source_sha256']).lower() != folder.name
                or not isinstance(record.get('entries'), list)):
            raise CardVersionDamaged('VERSION_RECORD_MISMATCH', source_sha256, version_id)
        return record

    def card_snapshot(self, source_sha256, version_id):
        """The card's bytes as the version was delivered, checked against its card reference; None when the
        paper's list does not name the version."""
        record = self.read_version(source_sha256, version_id)
        if record is None:
            return None
        version_id = version_id.lower()
        path = windows_io_path(self._folder(source_sha256) / 'v' / f'{version_id}.card.md')
        try:
            data = path.read_bytes()
        except OSError:
            raise CardVersionDamaged('CARD_SNAPSHOT_MISSING', source_sha256, version_id) from None
        if hashlib.sha256(data).hexdigest().upper() != str(record['card_ref']['sha256']).upper():
            raise CardVersionDamaged('CARD_SNAPSHOT_MISMATCH', source_sha256, version_id)
        return data

    def card_file(self, source_sha256, version_id):
        """Where a version's card is kept (v/<card_version_id>.card.md under root), to be copied as it is: into the
        project of an Agent's card a person adopted (research/workspace/card_drafts.py adopted)."""
        return self._folder(source_sha256) / 'v' / f'{version_id.lower()}.card.md'

    def resolve_visible_version(self, scope, source_sha256):
        """The version of the paper a scope sees now, apart from reading a version named by its id (read_version):
        {card_version_id, current_state, label, readable_history: [{card_version_id, revision}], matched_by?}.

        scope {'kind': 'library'}: the paper's current version, label 'current', every version in the history.
        scope {'kind': 'project', 'project_id', 'card_materials': [{job_id or None, content_hash}]}: the versions
        of the card materials the project holds, found by job and card hash, or by the card hash alone for a
        material that does not keep its job (the lowest revision of the versions with those bytes; matched_by says
        which); card_version_id is the paper's current version when a person chose it (set_current) and the project
        holds it, else the latest of them, label 'project_included', and only they are in the history.

        current_state is of the version returned, worked out now: 'available' when its card's bytes read as
        registered, 'missing' when they do not or when the paper has versions and none is current; None when there
        is no version to give. A storage location that is not connected and a paper with only analyses are known
        to the library row, not here (product_controller.py visible_card_version)."""
        kind = scope.get('kind') if isinstance(scope, dict) else None
        if kind not in ('library', 'project'):
            raise ValueError('CARD_VERSION_SCOPE_INVALID')
        try:
            paper = self.list_versions(source_sha256)
        except CardVersionDamaged:
            paper = {'versions': [], 'current': None, 'damaged': True}
        listed = (paper or {}).get('versions') or []
        if kind == 'library':
            current = ((paper or {}).get('current') or {}).get('card_version_id')
            state = self._state(source_sha256, current) if current else (
                'missing' if listed or (paper or {}).get('damaged') else None)
            return {'card_version_id': current, 'current_state': state, 'label': 'current',
                    'readable_history': [{'card_version_id': v['card_version_id'], 'revision': v['revision']}
                                         for v in listed]}
        held, how = {}, {}
        for material in scope.get('card_materials') or []:
            card_hash = str(material.get('content_hash') or '').upper()
            job = material.get('job_id')
            same = [v for v in listed if str(v.get('card_sha256') or '').upper() == card_hash
                    and (not job or v.get('job_id') == job)]
            if same:
                first = min(same, key=lambda v: v['revision'])
                held[first['card_version_id']] = first
                how.setdefault(first['card_version_id'], 'job_and_card_hash' if job else 'card_hash_only')
        ordered = sorted(held.values(), key=lambda v: v['revision'])
        if not ordered:
            return {'card_version_id': None, 'current_state': 'missing' if (paper or {}).get('damaged') else None,
                    'label': 'project_included', 'readable_history': [], 'matched_by': None}
        current = (paper or {}).get('current') or {}
        chosen = current.get('card_version_id') if current.get('chosen') else None
        latest = chosen if chosen in held else ordered[-1]['card_version_id']
        return {'card_version_id': latest, 'current_state': self._state(source_sha256, latest),
                'label': 'project_included',
                'readable_history': [{'card_version_id': v['card_version_id'], 'revision': v['revision']}
                                     for v in ordered],
                'matched_by': how[latest]}

    # -- registering --

    def register(self, card_ref, card, chunks=None, *, chunks_ref=None, parent=None, analysis_versions=(),
                 registered_by='delivery', current='move'):
        """Registers the card version card_ref names, with the card's bytes and the rows of the chunks it was made
        from (Chunks.jsonl, file order; None when they cannot be read), and returns {card_version_id, revision,
        registered (False when it was registered before), current (whether it is the current version now)}.
        A version made current here is no longer one a person chose (set_current).

        parent: the version that was current when the card's job started; one the paper does not list is none.
        Its entries are matched to this version's (lineage). registered_by: 'delivery', 'legacy_backfill' or
        'agent_draft' (a card an Agent handed back, agent_cards.py, whose card reference names the draft as its job).
        current: 'move' (a new delivery becomes current), 'if_none' (a card made before versions were kept becomes
        current only when the paper has no current version) or 'keep'. A card registered before only gets the
        analyses not yet in its record: the version, its revision and the current version stay as they are.

        Registrations of one paper wait for each other across processes; one that cannot get the paper's lock in
        about ten seconds raises OSError and writes nothing."""
        if current not in CURRENT or registered_by not in REGISTERED_BY:
            raise ValueError('CARD_VERSION_REGISTRATION_INVALID')
        card_ref = {key: card_ref[key] for key in CARD_REF_KEYS}
        source = str(card_ref['source_sha256'])
        folder = self._folder(source)
        if folder is None or not _is_sha256(card_ref['sha256']):
            raise ValueError('CARD_REF_INVALID')
        version_id = card_version_id(card_ref)
        if hashlib.sha256(card).hexdigest().upper() != str(card_ref['sha256']).upper():
            raise CardVersionDamaged('CARD_SNAPSHOT_MISMATCH', source, version_id)
        with log_lock(windows_io_path(folder / 'paper.json')):
            paper = self.list_versions(source) or {
                'record_schema_version': RECORD_SCHEMA_VERSION, 'source_sha256': source,
                'paper_id': _paper_id(source), 'versions': [], 'current': None}
            listed = {v['card_version_id']: v for v in paper['versions']}
            if version_id in listed:
                self._add_analyses(source, version_id, analysis_versions)
                return {'card_version_id': version_id, 'revision': listed[version_id]['revision'],
                        'registered': False,
                        'current': (paper.get('current') or {}).get('card_version_id') == version_id}
            parent = parent.lower() if isinstance(parent, str) and parent.lower() in listed else None
            record = version_record(card_ref, card, chunks, chunks_ref=chunks_ref,
                                    parent=self.read_version(source, parent) if parent else None,
                                    analysis_versions=analysis_versions, registered_by=registered_by)
            if record is None:
                raise ValueError('CARD_NOT_READABLE')
            write_atomic(folder / 'v' / f'{version_id}.card.md', card, journal=False)
            write_atomic(folder / 'v' / f'{version_id}.json', _json_bytes(record), journal=False)
            revision = max((v['revision'] for v in paper['versions']), default=0) + 1
            paper['versions'].append({
                'card_version_id': version_id, 'revision': revision, 'job_id': card_ref['job_id'],
                'card_sha256': card_ref['sha256'], 'parent_card_version_id': parent,
                'published_at': datetime.now().astimezone().isoformat(timespec='minutes')})
            if current == 'move' or (current == 'if_none' and not paper.get('current')):
                paper['current'] = {'card_version_id': version_id, 'card_ref': card_ref}
            write_atomic(folder / 'paper.json', _json_bytes(paper), journal=False)
        return {'card_version_id': version_id, 'revision': revision, 'registered': True,
                'current': paper['current']['card_version_id'] == version_id if paper.get('current') else False}

    def set_current(self, source_sha256, version_id, *, expected, chosen):
        """Makes a version the paper lists its current card as a person chose it (chosen: CHOSEN) and returns
        {card_version_id, changed}. expected: the current version the person saw, None for none; another one now
        raises ValueError CARD_VERSION_CONFLICT:<the current one> and nothing changes. A version already current stays
        as it is. CARD_VERSION_NOT_FOUND for a version the paper does not list."""
        if chosen not in CHOSEN:
            raise ValueError('CARD_VERSION_CHOICE_INVALID')
        folder = self._listed(source_sha256, version_id)
        if folder is None:
            raise ValueError('CARD_VERSION_NOT_FOUND')
        version_id = version_id.lower()
        with log_lock(windows_io_path(folder / 'paper.json')):
            paper = self.list_versions(source_sha256)
            current = (paper.get('current') or {}).get('card_version_id')
            if current == version_id:
                return {'card_version_id': version_id, 'changed': False}
            if current != (expected.lower() if isinstance(expected, str) else expected):
                raise ValueError('CARD_VERSION_CONFLICT:' + (current or ''))
            paper['current'] = {'card_version_id': version_id,
                                'card_ref': self.read_version(source_sha256, version_id)['card_ref'],
                                'chosen': chosen, 'chosen_at': datetime.now().astimezone().isoformat(timespec='seconds')}
            write_atomic(folder / 'paper.json', _json_bytes(paper), journal=False)
        return {'card_version_id': version_id, 'changed': True}

    def add_analyses(self, card_ref, analyses):
        """Adds analyses made from the card card_ref names (the analysis versions of its delivery record) to that
        card's version; False when the card is not registered, and nothing is kept for it then."""
        source = str(card_ref['source_sha256'])
        folder = self._folder(source)
        if folder is None:
            return False
        with log_lock(windows_io_path(folder / 'paper.json')):
            return self._add_analyses(source, card_version_id(card_ref), analyses)

    def _add_analyses(self, source, version_id, analyses):
        record = self.read_version(source, version_id)
        if record is None:
            return False
        kept = record.get('analysis_versions') or []
        new = [a for a in _json_copy(list(analyses)) if a not in kept]
        if new:
            record['analysis_versions'] = kept + new
            write_atomic(self._folder(source) / 'v' / f'{version_id}.json', _json_bytes(record), journal=False)
        return True

    # -- helpers --

    def _state(self, source_sha256, version_id):
        try:
            return 'available' if self.card_snapshot(source_sha256, version_id) is not None else 'missing'
        except CardVersionDamaged:
            return 'missing'

    def _folder(self, source_sha256):
        return self.root / source_sha256.lower() if _is_sha256(source_sha256) else None

    def _listed(self, source_sha256, version_id):
        if not _is_sha256(version_id):
            return None
        paper = self.list_versions(source_sha256)
        if paper is None or version_id.lower() not in {v['card_version_id'].lower() for v in paper['versions']}:
            return None
        return self._folder(source_sha256)

    @staticmethod
    def _read_json(path, code, source_sha256, version_id=None):
        try:
            value = json.loads(windows_io_path(path).read_bytes().decode('utf-8'))
        except (OSError, ValueError):
            raise CardVersionDamaged(code, source_sha256, version_id) from None
        if not isinstance(value, dict):
            raise CardVersionDamaged(code, source_sha256, version_id)
        return value


def version_record(card_ref, card, chunks=None, *, chunks_ref=None, parent=None, analysis_versions=(),
                   registered_by='delivery'):
    """The record of the card version card_ref names (the layout of the module's docstring), matched to the parent
    version's record; None for bytes that are no card."""
    projected = card_entries(card)
    if projected is None:
        return None
    version_id = card_version_id(card_ref)
    source = str(card_ref['source_sha256'])
    known = passages(chunks or [])
    entries = [dict(entry, evidence=evidence(entry, known)) for entry in projected['entries']]
    not_extracted = _match(version_id, entries, parent)
    return {
        'record_schema_version': RECORD_SCHEMA_VERSION, 'source_sha256': source, 'paper_id': _paper_id(source),
        'card_version_id': version_id, 'card_ref': {key: card_ref[key] for key in CARD_REF_KEYS},
        'parent_card_version_id': parent['card_version_id'] if parent else None,
        'chunks_ref': dict(chunks_ref) if chunks_ref else None,
        'projection_version': ENTRY_PROJECTION_VERSION, 'card_schema_version': projected['card_schema_version'],
        'card_language': projected['card_language'], 'title': projected['title'], 'card': projected['card'],
        'entries': [{'entry_id': e.pop('entry_id'), **{k: e[k] for k in ('field_path', 'kind', 'raw_value',
                                                                          'anchors', 'status')},
                     'lineage': e['lineage'], 'evidence': e['evidence']} for e in entries],
        'not_extracted': not_extracted, 'analysis_versions': _json_copy(list(analysis_versions)),
        'registered_by': registered_by}


# -- evidence --

def passages(rows):
    """{chunk id: {page, section, text, table, condition, header}} of a paper's Chunks.jsonl rows in file order.
    A table passage has the label of its caption (table: 'Table 3'), the rest of the caption (condition) and the
    cells of its first row (header). Which caption is a table's is decided on the whole page, as where an entry is
    located in a project's text (research/workspace/entry_evidence.py, table_at): a page puts its captions on one
    side of its tables. A table passage whose tables have no caption, or not the same one, has none."""
    rows = [r for r in rows if isinstance(r, dict) and r.get('chunk_id')]
    captions = _captions(rows)
    found = {}
    for i, row in enumerate(rows):
        text = str(row.get('text') or '')
        place = {'page': row.get('page_start'), 'section': str(row.get('section_path') or '').strip() or None,
                 'text': text, 'table': None, 'condition': None, 'header': None}
        if row.get('block_type') == 'table':
            first = next((line for line in text.splitlines() if line.strip().startswith('|')), '')
            place['header'] = [cell for _start, _end, cell in _cells(first.strip()) or []] or None
            label = _TABLE_CAPTION.match(captions[i]) if i in captions else None
            if label:
                place['table'] = re.sub(r'\s+', ' ', label.group(1))
                place['condition'] = captions[i][label.end():].strip() or None
        found[str(row['chunk_id'])] = place
    return found


def _captions(rows):
    """{row number: caption} of the table passages whose tables have one caption, read in the text of their page:
    the rows of one page_start in file order, one line after the other."""
    from memorive.research.workspace.entry_evidence import table_at  # here, not at the top: research.workspace imports this module
    pages = {}
    for i, row in enumerate(rows):
        pages.setdefault(row.get('page_start'), []).append(i)
    found = {}
    for numbers in pages.values():
        texts = [str(rows[i].get('text') or '') for i in numbers]
        page, start = '\n'.join(texts), 0
        for i, text in zip(numbers, texts):
            if rows[i].get('block_type') == 'table':
                spans, at, in_table = set(), start, False
                for line in text.split('\n'):
                    is_row = line.lstrip().startswith('|')
                    if is_row and not in_table:  # a table begins: its caption
                        spans.add((table_at(page, at) or {}).get('caption'))
                    in_table, at = is_row, at + len(line) + 1
                if len(spans) == 1 and None not in spans:
                    found[i] = page[slice(*spans.pop())].strip()
            start += len(text) + 1
    return found


def evidence(entry, known):
    """The entry's places, one per anchor, in the passages known (passages()): page, section, table and condition
    of its passage; for a quote that stands once in the passage its code-point range (end not included), and for a
    key number whose quote is one row of its table the row name, the column name and the ranges of the value cell
    and the row name."""
    found = []
    for anchor in entry['anchors']:
        chunk = anchor.get('chunk_id')
        passage = known.get(chunk) if chunk else None
        place = {'anchor_id': anchor['anchor_id'], 'chunk_id': chunk, 'page': None, 'section': None, 'table': None,
                 'row_name': None, 'col_name': None, 'condition': None, 'ranges': []}
        quote = anchor.get('quote')
        if passage:
            place.update(page=passage['page'], section=passage['section'], table=passage['table'],
                         condition=passage['condition'])
            if quote and passage['text'].count(quote) == 1:
                start = passage['text'].index(quote)
                place['ranges'].append({'start': start, 'end': start + len(quote), 'role': 'quote'})
                cell = _cell(quote, entry['raw_value'], passage['header']) if entry['kind'] == 'key_data' else None
                if cell:
                    (row_start, row_end, row), (value_start, value_end), column = cell
                    place.update(row_name=row, col_name=column)
                    place['ranges'] += [{'start': start + value_start, 'end': start + value_end, 'role': 'value_cell'},
                                        {'start': start + row_start, 'end': start + row_end, 'role': 'row_header'}]
        found.append(place)
    return found


def _cells(line):
    """[(start, end, text)] of the cells of a Markdown table row, each stripped, in the line's code points; None
    for a line that is not one whole row."""
    if not (line.startswith('|') and line.endswith('|')) or len(line) < 2:
        return None
    bars = [i for i, ch in enumerate(line) if ch == '|']
    cells = []
    for left, right in zip(bars, bars[1:]):
        raw = line[left + 1:right]
        start = left + 1 + len(raw) - len(raw.lstrip())
        cells.append((start, start + len(raw.strip()), raw.strip()))
    return cells


def _cell(quote, number, header):
    """((row start, row end, row name), (value start, value end), column name) of a key number in its quoted row,
    in the quote's code points; None unless the quote is one whole row with the table's columns and its value stands
    in exactly one cell after the row name."""
    cells = _cells(quote)
    if not cells or not header or len(cells) != len(header) or len(cells) < 2 or not isinstance(number, dict):
        return None
    value, unit = ('' if number.get(key) is None else str(number.get(key)).strip() for key in ('value', 'unit'))
    forms = {value, value + unit, f'{value} {unit}'} if value else set()
    hits = [i for i, (_s, _e, text) in enumerate(cells) if i and text in forms]
    if len(hits) != 1 or not cells[0][2] or not header[hits[0]]:
        return None
    start, end, _text = cells[hits[0]]
    return cells[0], (start, end), header[hits[0]]


# -- matching a version to its parent --

def _match(version_id, entries, parent):
    """Gives each entry its entry_id and lineage, matched to the parent's record (None for a first version), and
    returns not_extracted: the parent's entries no entry keeps."""
    for entry in entries:
        entry['lineage'] = {'inherited_from': None, 'match_basis': None, 'matched': [], 'candidates': []}
    olds = parent['entries'] if parent else []
    news = {_key(e): [] for e in entries}
    for e in entries:
        news[_key(e)].append(e)
    before = {}
    for o in olds:
        before.setdefault(_key(o), []).append(o)
    kept = set()
    for e in entries:
        key = _key(e)
        same = before.get(key, []) if key else []
        if key and len(same) == 1 and len(news[key]) == 1 and _same_qualifiers(e, same[0]):
            o = same[0]
            e['entry_id'] = o['entry_id']
            e['lineage'].update(inherited_from={'card_version_id': parent['card_version_id'],
                                                'entry_id': o['entry_id']},
                                match_basis='same_table_cell' if key[0] == 'cell' else 'same_quote_range',
                                matched=_pairs(o, e, key))
            kept.add(o['entry_id'])
        else:
            e['entry_id'] = new_entry_id(version_id, e['field_path'])
            listed = {}
            for _i, o, reason in sorted(_candidates(e, olds, entries), key=lambda c: (REASONS.index(c[2]), c[0])):
                listed.setdefault(o['entry_id'], reason)
            e['lineage']['candidates'] = [{'card_version_id': parent['card_version_id'], 'entry_id': entry_id,
                                           'reason': reason} for entry_id, reason in listed.items()]
    return [{'entry_id': o['entry_id'], 'from_card_version_id': parent['card_version_id']}
            for o in olds if o['entry_id'] not in kept]


def _key(entry):
    """What pins an entry to one place in the paper: ('cell', table, row, column) of a key number, ('text', field,
    places) of a text entry; None when nothing does."""
    if entry['kind'] == 'key_data':
        cells = [p for p in entry['evidence'] if p['table'] and p['row_name'] and p['col_name']]
        return ('cell', cells[0]['table'], cells[0]['row_name'], cells[0]['col_name']) if len(cells) == 1 else None
    places = _places(entry)
    return ('text', _field(entry), places) if places else None


def _places(entry):
    """(page, section, quote) of each quote of the entry's own anchors that stands once in its passage, sorted;
    None when a quote of them does not, or when the entry has no anchor of its own (an item of a list field of a card
    before v7 shares its field's anchors, a comparison there has none, a v1 card's anchor stands for the whole
    card)."""
    whole = entry['field_path'].count('/') == 1
    found = []
    for anchor, place in zip(entry['anchors'], entry['evidence']):
        if not (anchor['scope'] == 'entry' or (anchor['scope'] == 'field' and whole)) or not anchor.get('quote'):
            continue
        if not any(r['role'] == 'quote' for r in place['ranges']):
            return None
        found.append((place['page'], place['section'], anchor['quote']))
    return tuple(sorted(found, key=lambda p: (str(p[0]), str(p[1]), p[2]))) or None


def _field(entry):
    return re.sub(r'/\d+$', '', entry['field_path'])


def _same_qualifiers(new, old):
    """A key number's value, unit, sample and statistics as both versions wrote them, under a caption that says
    the table's condition; a comparison's object, condition and groups (data contract 2.3: a comparison of a v7
    card has places of its own, so two comparisons can quote the same caption); any other text entry needs nothing
    more than its places."""
    if new['kind'] == 'comparison':
        return all(_part(new, part) == _part(old, part) for part in ('object', 'condition', 'groups'))
    if new['kind'] != 'key_data':
        return True
    condition = [p['condition'] for p in new['evidence'] if p['row_name']]
    before = [p['condition'] for p in old['evidence'] if p['row_name']]
    return bool(condition and condition[0] and condition == before and _value(new) == _value(old)
            and _plain(new['raw_value'].get('sample')) == _plain(old['raw_value'].get('sample'))
            and _plain(new['raw_value'].get('stat')) == _plain(old['raw_value'].get('stat')))


def _part(entry, name):
    """One part of a comparison as written, its groups in any order."""
    value = entry['raw_value'].get(name) if isinstance(entry['raw_value'], dict) else None
    return sorted(_plain(v) for v in value) if isinstance(value, list) else _plain(value)


def _pairs(old, new, key):
    """[{old_evidence, new_evidence}]: the places of the two versions the match stands on."""
    if key[0] == 'cell':
        return [{'old_evidence': i, 'new_evidence': j}
                for j, n in enumerate(new['evidence']) if n['row_name']
                for i, o in enumerate(old['evidence']) if o['row_name']]
    spot = lambda anchor, place: (place['page'], place['section'], anchor['quote']) if any(
        r['role'] == 'quote' for r in place['ranges']) else None
    return [{'old_evidence': i, 'new_evidence': j}
            for j, (na, n) in enumerate(zip(new['anchors'], new['evidence'])) if spot(na, n)
            for i, (oa, o) in enumerate(zip(old['anchors'], old['evidence'])) if spot(oa, o) == spot(na, n)]


def _candidates(new, olds, news):
    """[(index in olds, old entry, reason)] of the parent's entries a new entry that keeps no id may be."""
    found = []
    if new['kind'] == 'key_data':
        key = _key(new)
        crowded = key and (sum(_key(o) == key for o in olds) > 1 or sum(_key(e) == key for e in news) > 1)
        for i, o in enumerate(olds):
            if o['kind'] != 'key_data':
                continue
            if key and _key(o) == key:
                found.append((i, o, 'ambiguous' if crowded else
                              'value_changed' if _value(o) != _value(new) else 'condition_changed'))
            elif _value(new)[0] and _value(o) == _value(new):
                same_table = _table(o) == _table(new)
                pinned = _key(o) and key
                found.append((i, o, 'ambiguous' if same_table and not pinned else 'same_value_other_row'))
        return found
    key = _key(new)
    if key:  # the same places as entries of the parent, kept by none: more than one on a side, or one each and a
        # comparison whose parts changed
        same = [(i, o) for i, o in enumerate(olds) if _key(o) == key]
        crowded = len(same) > 1 or sum(_key(e) == key for e in news) > 1
        found += [(i, o, 'ambiguous' if crowded else 'condition_changed') for i, o in same]
    field = [(i, o) for i, o in enumerate(olds) if _field(o) == _field(new) and o['kind'] == new['kind']]
    words = _words(new['raw_value'])
    alike = [e for e in news if _field(e) == _field(new)]
    for i, o in field:
        theirs = _words(o['raw_value'])
        if words and words < theirs and sum(bool(_words(e['raw_value'])) and _words(e['raw_value']) < theirs
                                            for e in alike) > 1:
            found.append((i, o, 'split'))
    parts = [(i, o) for i, o in field if _words(o['raw_value']) and _words(o['raw_value']) < words]
    if len(parts) > 1:
        found += [(i, o, 'merge') for i, o in parts]
    if not found:
        scored = [(_similar(words, _words(o['raw_value'])), i, o) for i, o in field]
        best = max((score for score, _i, _o in scored), default=0)
        found += [(i, o, 'text_similar') for score, i, o in scored if score >= TEXT_SIMILAR and score == best]
    return found


def _value(entry):
    raw = entry['raw_value'] if isinstance(entry['raw_value'], dict) else {}
    return _plain(raw.get('value')), _plain(raw.get('unit'))


def _table(entry):
    tables = {p['table'] for p in entry['evidence']}
    return tables.pop() if len(tables) == 1 else None


def _plain(value):
    """A value as text with its spaces and case set aside, so two cards that wrote it alike compare equal."""
    if value is None:
        return None
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, sort_keys=True)
    return ' '.join(text.split()).casefold()


def _words(value):
    if isinstance(value, dict):
        value = ' '.join(' '.join(map(str, v)) if isinstance(v, list) else str(v) for v in value.values()
                         if v is not None)
    return frozenset(_WORDS.findall(str(value or '').casefold()))


def _similar(a, b):
    return len(a & b) / len(a | b) if a and b else 0


def _paper_id(source_sha256):
    from memorive.documents.library.product_controller import paper_row_id
    return paper_row_id(source_sha256)


def _json_copy(value):
    return json.loads(json.dumps(value, ensure_ascii=False))


def _json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode('utf-8')


def _is_sha256(value):
    return isinstance(value, str) and bool(_SHA256.fullmatch(value))
