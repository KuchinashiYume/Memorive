"""The card entry index of a project (data contract 4.3): each entry of the card versions the project holds by the
parts a search reads (card_entry_fields, a row for each part: research_fields.entry_leaves, and the quotes of its
anchors: quotes()), and where each of its anchors stands in the paper's text the project holds (card_entry_locations:
entry_evidence.py's locations).

Both are derived. They are kept in the research workspace database apart from the excerpts: no material's file
holds them, and clearing them takes no answer's evidence with it. A build reads the versions the project holds of
each of its papers (paper_reading.held, through the library's card versions, never their folder), the project's
materials and their excerpts, and replaces the project's rows in one transaction. Its generation is the hash of all
it read (each material's hash and page layout) and of the formats of this index and of the entries: the same files
give the same generation and the same rows, and a new format builds again a card whose bytes did not change. A build
after one that could not read the project's text for a place (source_unavailable: a drive not connected) builds
again, as the text may be there now. A version whose record or card cannot be read is named in the build's
unavailable with the library's code and gives no rows; the other versions are built. It writes nothing of the
library: no entry, version or lineage. Entries a card does not let be cited give no rows
(research_fields.citable_entries), and no row links one entry to another: a comparison does not say which of the
key numbers it holds.

search() gives each entry with words of the query in any of its parts once, with all its parts. built() is build()
for what adds files or rebuilds the workspace: an error of the build goes to the runtime log, and what asked for it is
done without the index; the next build makes it.
"""
from __future__ import annotations

import json

from memorive.documents.library.card_versions import CardVersionDamaged
from memorive.research.ranking.research_fields import ENTRY_FIELDS_KEY, citable_entries
from memorive.research.ranking.word_search import words
from memorive.research.workspace.entry_evidence import TEXT_LAYERS, EntryEvidence
from memorive.research.workspace.evidence import checking_each_file_once
from memorive.research.workspace.paper_reading import PaperReading
from memorive.research.workspace.store import digest, packed

# The shape of this index's rows: a change builds every project again.
INDEX_FORMAT = 2
TABLES = (
    'CREATE TABLE IF NOT EXISTS card_entry_fields(project_id TEXT NOT NULL, source_sha256 TEXT NOT NULL, '
    'card_version_id TEXT NOT NULL, entry_id TEXT NOT NULL, leaf TEXT NOT NULL, kind TEXT NOT NULL, '
    'field_path TEXT NOT NULL, text TEXT NOT NULL, '
    'PRIMARY KEY(project_id, source_sha256, card_version_id, entry_id, leaf))',
    'CREATE TABLE IF NOT EXISTS card_entry_locations(project_id TEXT NOT NULL, source_sha256 TEXT NOT NULL, '
    'card_version_id TEXT NOT NULL, entry_id TEXT NOT NULL, anchor_id TEXT NOT NULL, n INTEGER NOT NULL, '
    'artifact_id TEXT NOT NULL, content_hash TEXT NOT NULL, evidence_id TEXT, status TEXT NOT NULL, '
    'location TEXT NOT NULL, PRIMARY KEY(project_id, source_sha256, card_version_id, entry_id, anchor_id, n))',
    'CREATE TABLE IF NOT EXISTS card_entry_builds(project_id TEXT PRIMARY KEY, generation TEXT NOT NULL, '
    'build TEXT NOT NULL)')
NAMES = ('card_entry_fields', 'card_entry_locations', 'card_entry_builds')


class CardEntryIndex:
    def __init__(self, workspace):
        self.reading = PaperReading(workspace)
        self.store = workspace.store
        with self.store.tx() as db:
            for table in TABLES:
                db.execute(table)

    def build(self, project):
        """The project's rows, made again when what they are made from changed: the build, {generation, versions:
        [[source_sha256, card_version_id]], unavailable: [{source_sha256, card_version_id, code}]}. A paper whose
        list of versions cannot be read is unavailable with card_version_id null."""
        papers = self.reading.papers(project)
        held, unavailable = [], []
        for source in sorted(papers):
            layers = papers[source]
            seen = self.reading.held(project, source, layers.get('card', []))
            if seen['current_state'] == 'missing' and not seen['readable_history']:
                unavailable.append({'source_sha256': source, 'card_version_id': None, 'code': 'PAPER_LIST_UNREADABLE'})
            for version in seen['readable_history']:
                version_id = version['card_version_id']
                try:
                    self.reading.versions.card_snapshot(source, version_id)
                    held.append((source, layers, self.reading.versions.read_version(source, version_id)))
                except CardVersionDamaged as damaged:
                    unavailable.append({'source_sha256': source, 'card_version_id': version_id, 'code': damaged.code})
        materials = sorted([a['id'], a['content_hash'], a.get('structure_binding')] for layers in papers.values()
                           for group in layers.values() for a in group)
        build = {'generation': digest({'index_format': INDEX_FORMAT, **ENTRY_FIELDS_KEY, 'materials': materials,
                                       'versions': [digest(record) for _s, _l, record in held],
                                       'unavailable': unavailable}),
                 'versions': [[source, record['card_version_id']] for source, _l, record in held],
                 'unavailable': unavailable}
        if (self.build_of(project) or {}).get('generation') == build['generation'] and not self._unread(project):
            return build
        fields, places = self._rows(project, held)
        with self.store.tx() as db:
            for name in NAMES:
                db.execute(f'DELETE FROM {name} WHERE project_id=?', (project,))
            db.executemany('INSERT INTO card_entry_fields VALUES(?,?,?,?,?,?,?,?)', fields)
            db.executemany('INSERT INTO card_entry_locations VALUES(?,?,?,?,?,?,?,?,?,?,?)', places)
            db.execute('INSERT INTO card_entry_builds VALUES(?,?,?)', (project, build['generation'], packed(build)))
        return build

    def _rows(self, project, held):
        fields, places = [], []
        locate = EntryEvidence(self.reading.ws.index).locate
        with checking_each_file_once():  # a file is hashed once in a build, however many anchors are looked up
            for source, layers, record in held:
                key = (project, source, record['card_version_id'])
                text = any(layers.get(layer) for layer in TEXT_LAYERS)
                for entry, leaves in citable_entries(record):
                    fields += [(*key, entry['entry_id'], leaf, entry['kind'], entry['field_path'], said)
                               for leaf, said in leaves + quotes(entry, leaves)]
                    for anchor in entry['anchors'] if text else []:
                        found, _read = locate(project, record, entry, anchor, layers)
                        places += [(*key, entry['entry_id'], anchor['anchor_id'], n, place['artifact_id'],
                                    place['content_hash'], place['evidence_id'], place['status'], packed(place))
                                   for n, place in enumerate(found)]
        return fields, places

    def search(self, project, query, limit=20):
        """The entries with words of the query in any of their parts, most words first, then in the order they were
        built: [{source_sha256, card_version_id, entry_id, kind, field_path, parts: {leaf: text}, matched: [leaf],
        locations: [status of each place of its anchors]}], one for each entry."""
        asked = set(words(query))
        found = {}
        with self.store.read() as db:
            for row in db.execute('SELECT * FROM card_entry_fields WHERE project_id=? ORDER BY rowid', (project,)):
                key = (row['source_sha256'], row['card_version_id'], row['entry_id'])
                entry = found.setdefault(key, {'source_sha256': key[0], 'card_version_id': key[1], 'entry_id': key[2],
                                               'kind': row['kind'], 'field_path': row['field_path'], 'parts': {},
                                               'matched': [], 'words': set()})
                entry['parts'][row['leaf']] = row['text']
                hit = asked & set(words(row['text']))
                if hit:
                    entry['matched'].append(row['leaf'])
                    entry['words'] |= hit
            ranked = sorted((e for e in found.values() if e['words']), key=lambda e: -len(e['words']))[:limit]
            for entry in ranked:
                del entry['words']
                entry['locations'] = [r['status'] for r in db.execute(
                    'SELECT status FROM card_entry_locations WHERE project_id=? AND source_sha256=? AND card_version_id=? '
                    'AND entry_id=? ORDER BY anchor_id, n',
                    (project, entry['source_sha256'], entry['card_version_id'], entry['entry_id']))]
        return ranked

    def _unread(self, project):
        """Whether the last build could not read the project's text for a place."""
        with self.store.read() as db:
            return db.execute("SELECT 1 FROM card_entry_locations WHERE project_id=? AND status='source_unavailable' "
                              'LIMIT 1', (project,)).fetchone() is not None

    def build_of(self, project):
        """The last build of the project, or None."""
        with self.store.read() as db:
            row = db.execute('SELECT build FROM card_entry_builds WHERE project_id=?', (project,)).fetchone()
        return json.loads(row['build']) if row else None

    def clear(self):
        """Every project's rows gone; the next build makes them from the files."""
        with self.store.tx() as db:
            for name in NAMES:
                db.execute(f'DELETE FROM {name}')


def quotes(entry, leaves):
    """The quotes of an entry's anchors as parts a search reads, [('/anchors/n/quote', text)]: the card's own words of
    the paper, which a grant to read the card covers (data contract 5), so a table's caption a condition quotes finds
    the entry with only the card in the project. A quote that is a table row is not taken, as its other cells would
    find the entry by numbers of other entries, nor one already said by a part of the entry."""
    said, found = {text for _leaf, text in leaves}, []
    for n, anchor in enumerate(entry['anchors']):
        text = ' '.join(str(anchor.get('quote') or '').split())
        if text and not text.startswith('|') and text not in said:
            said.add(text)
            found.append((f'/anchors/{n}/quote', text))
    return found


def built(index, project, step):
    """index.build(project), or None with the error written to the runtime log (step: what asked for the build)."""
    try:
        return index.build(project)
    except Exception as error:  # the index is derived: the files were added, the workspace rebuilt, without it
        try:
            from memorive.platform.logs import log_error
            log_error('CardEntryIndex', '未能建项目的卡片条目索引(入库或重建照常完成,下次建时补上)', context={
                'step': step, 'project_id': project, 'error': type(error).__name__})
        except Exception:  # a log that cannot be written changes nothing
            pass
        return None
