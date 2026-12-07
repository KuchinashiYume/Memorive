"""A person's notes beside the entries of a paper's card (批注): what they decided about an entry and why, in their own
words, kept apart from the card. A note is a record of the project it was written in ('entry_note', kept in files as
records/entry_note.jsonl in the project's folder; file_kinds.py, DATA_FILES.md). It keeps
- the paper (source_sha256) and the project;
- written_on: the entry it was written beside, as that card version has it (documents/library/card_versions.py): the
  version and its revision, the entry's id, its place in the card, kind, value, anchors and evidence;
- the person's text;
- link: the entry it belongs to now, and relinks: each time the person linked it to another entry (from, to, at, by).

Which entry of a card version a note stands beside: the entry with the id of its link, or else with the id of an entry
it was linked to before, the latest first. card_versions.py gives an entry of a new version its parent's id only when
exactly one entry of each version stands in the same place of the paper, so a note follows a card made again only
along such inheritance. In a version that has none of those ids the note waits to be linked again (待重新关联): the
entry it was linked to still reads in its own version (library.card_version_entry opens it with its passages), and
the person links the note to the entry of their choice. Nothing links a note to an entry by itself because the entry
reads alike or has the same value.

Notes are the person's own: no card, card entry index (card_entry_index.py) or search index takes their text, and the
methods here are the desktop's only; developer_api.py serves none of them to an Agent.
"""
import copy

from memorive.documents.library.card_versions import CardVersionDamaged
from memorive.research.workspace.store import now, uid

METHODS = frozenset({'memo.entry_notes', 'memo.entry_note_add', 'memo.entry_note_edit', 'memo.entry_note_relink',
                     'memo.entry_note_delete'})
KIND = 'entry_note'
SCHEMA = 'MemoEntryNote-v1'
MAX_TEXT = 20000
# What a note keeps of the entry it was written beside, from the version record (card_versions.py).
ENTRY_KEYS = ('entry_id', 'field_path', 'kind', 'raw_value', 'anchors', 'evidence')


class EntryNotes:
    def __init__(self, workspace):
        self.ws = workspace
        self.store = workspace.store

    def call(self, method, params):
        routes = {'memo.entry_notes': self.notes, 'memo.entry_note_add': self.add, 'memo.entry_note_edit': self.edit,
                  'memo.entry_note_relink': self.relink, 'memo.entry_note_delete': self.delete}
        return routes[method](**params)

    # Reading -----------------------------------------------------------------------------------

    def notes(self, source_sha256, card_version_id=None, project=None):
        """The notes on a paper, of one project or (project None) of every one, each with where it stands in the card
        version card_version_id: shown {state 'attached', entry_id, field_path} or {state 'pending'}. Without a version
        (a card that is no version yet) every note is pending."""
        source = str(source_sha256).upper()
        record = self._version(source, card_version_id) if card_version_id else None
        at = {entry['entry_id']: entry['field_path'] for entry in (record or {}).get('entries', [])}
        shown = []
        for note in self.store.list(KIND, project):
            if str(note.get('source_sha256') or '').upper() != source:
                continue
            entry_id = next((linked for linked in _linked(note) if linked in at), None)
            shown.append(dict(note, shown={'state': 'attached', 'entry_id': entry_id, 'field_path': at[entry_id]}
                              if entry_id else {'state': 'pending', 'entry_id': None, 'field_path': None}))
        return {'schema_version': 'MemoEntryNotes-v1', 'source_sha256': source,
                'card_version_id': record['card_version_id'] if record else None,
                'notes': sorted(shown, key=lambda n: (n['written_at'], n['id']))}

    # Writing -----------------------------------------------------------------------------------

    def add(self, project, source_sha256, card_version_id, field_path, text):
        """A new note beside the entry at field_path of card version card_version_id."""
        if not self.store.get('project', project):
            raise ValueError('PROJECT_NOT_FOUND')
        text = _text(text)
        record, entry = self._entry(source_sha256, card_version_id, field_path)
        at = now()
        written_on = {'card_version_id': record['card_version_id'],
                      'revision': self._revision(record['source_sha256'], record['card_version_id']),
                      **{key: copy.deepcopy(entry[key]) for key in ENTRY_KEYS}}
        note = {'schema_version': SCHEMA, 'source_sha256': record['source_sha256'], 'project': project, 'text': text,
                'written_on': written_on, 'link': _link(record, entry), 'relinks': [], 'written_at': at,
                'edited_at': at}
        return self.store.put(KIND, uid('note_'), project, note, expected=0)

    def edit(self, note_id, revision, text):
        text = _text(text)
        with self.store.tx() as db:
            note = self._note(note_id, db)
            return self.store.put(KIND, note_id, note['project'], dict(note, text=text, edited_at=now()),
                                  expected=revision, db=db)

    def relink(self, note_id, revision, card_version_id, field_path):
        """Links a note to the entry at field_path of card version card_version_id, the person's choice; the link it
        had goes into relinks. A note linked to that entry already stays as it is."""
        with self.store.tx() as db:
            note = self._note(note_id, db)
            record, entry = self._entry(note['source_sha256'], card_version_id, field_path)
            if entry['entry_id'] == note['link']['entry_id']:
                return note
            to = _link(record, entry)
            relinks = note['relinks'] + [{'from': note['link'], 'to': to, 'at': now(), 'by': 'person'}]
            return self.store.put(KIND, note_id, note['project'], dict(note, link=to, relinks=relinks),
                                  expected=revision, db=db)

    def delete(self, note_id, revision):
        with self.store.tx() as db:
            if self._note(note_id, db)['revision'] != revision:
                raise ValueError('REVISION_CONFLICT')
            self.store.delete(KIND, note_id, db)
        return {'note_id': note_id, 'deleted': True}

    # Helpers -----------------------------------------------------------------------------------

    def _note(self, note_id, db):
        note = self.store.get(KIND, note_id, db=db)
        if note is None:
            raise ValueError('ENTRY_NOTE_NOT_FOUND')
        return note

    def _versions(self):
        versions = self.ws.paper_reading.versions
        if versions is None:
            raise ValueError('CARD_VERSIONS_UNAVAILABLE')
        return versions

    def _version(self, source, version_id):
        """The record of a version of the paper, read by its id whichever version is current."""
        try:
            record = self._versions().read_version(str(source).upper(), str(version_id))
        except CardVersionDamaged:
            raise ValueError('CARD_VERSION_UNAVAILABLE') from None
        if record is None:
            raise ValueError('CARD_VERSION_NOT_FOUND')
        return record

    def _entry(self, source, version_id, field_path):
        record = self._version(source, version_id)
        entry = next((e for e in record['entries'] if e['field_path'] == field_path), None)
        if entry is None:
            raise ValueError('CARD_ENTRY_NOT_FOUND')
        return record, entry

    def _revision(self, source, version_id):
        """The number the version is shown by ("version 2")."""
        listed = (self._versions().list_versions(source) or {}).get('versions') or []
        return next((v['revision'] for v in listed if v['card_version_id'] == version_id), None)


def _link(record, entry):
    return {'card_version_id': record['card_version_id'], 'entry_id': entry['entry_id']}


def _linked(note):
    """The ids of the entries a note has been linked to, the latest first."""
    ids = [note['link']['entry_id']] + [change['from']['entry_id'] for change in reversed(note['relinks'])]
    return list(dict.fromkeys(ids))


def _text(text):
    if not isinstance(text, str) or not text.strip():
        raise ValueError('ENTRY_NOTE_TEXT_REQUIRED')
    if len(text) > MAX_TEXT:
        raise ValueError('ENTRY_NOTE_TEXT_TOO_LONG')
    return text.strip()
