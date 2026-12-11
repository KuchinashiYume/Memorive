"""Reading a paper by its card, as a registered Agent does it (research/workspace/paper_reading.py, reached through
developer_api.py and developer_protocol.py): the first Agent task of
samples/card_entries/first_agent_task.json in a project with the card and the paper's text and in one with only the
card, a project that holds the older of two card versions, what a client is told once its grant changes, and the
published interface (api-v1.schema.json, the guide) naming what the program serves. The card versions are the
samples', laid out where the library keeps them. No model is asked.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from memorive.documents.library.card_versions import FOLDER
from memorive.platform.folders.policy import ProfileFolderManager
from memorive.research.workspace.card_entry_index import CardEntryIndex
from memorive.research.workspace.developer_api import METHOD_SCOPE, SCHEMAS, VERSION, WHERE_GRANTED, developer_folder
from memorive.research.workspace.paper_reading import quoted_place, summary
from memorive.research.workspace.service import ResearchWorkspace
from tests.card_entries_samples import EXPECTED, FIRST_AGENT_TASK as TASK, SAMPLES, SOURCE_SHA256 as SOURCE, card_versions

WITH_PAPER, CARD_ONLY = TASK['with_card_and_paper'], TASK['card_only']
PAPER_ID, VERSION_ID, ENTRY_ID = TASK['paper']['paper_id'], TASK['version']['card_version_id'], TASK['entry']['entry_id']
ANCHOR = TASK['entry']['field_path']  # a key number names its own place: its anchor is the item
VERSIONS = json.loads((SAMPLES / 'card_versions' / 'paper.json').read_text(encoding='utf-8'))['versions']
EXPECTED_B = EXPECTED['cards']['cards/b.md']
FIRST_VERSION = next(v['card_version_id'] for v in VERSIONS if v['revision'] == 1)
READ_METHODS = ('memo.paper_search', 'memo.card_entries', 'memo.read_card_entry', 'memo.read_entry_evidence')
ENTRY_POINT = Path(__file__).resolve().parents[1] / 'source/memorive/research/workspace/agent_entry.py'


class Desk:
    """A data folder as the program lays it out, the sample's card versions in its library, and two projects: 'default'
    holds the card and the paper's text, the other only the card."""

    def __init__(self, root):
        folders = ProfileFolderManager(root / 'profile')
        self.versions = card_versions(folders.path_for('LIBRARY') / FOLDER)
        self.ws = ResearchWorkspace(folders.path_for('WORKSPACE') / 'research_workspace', catalog=lambda: [])
        self.card_only = self.ws.project_save('Card only')['id']
        self.materials = {('default', layer): self.add('default', layer, name) for layer, name in WITH_PAPER['layers'].items()}
        self.materials.update({(self.card_only, layer): self.add(self.card_only, layer, name)
                               for layer, name in CARD_ONLY['layers'].items()})

    def add(self, project, layer, name, source=SOURCE):
        """A file of a paper added to a project as library_bridge.library_add adds it."""
        path = SAMPLES / name
        return self.ws.index.add_library_file(
            project, path=path, root=SAMPLES, external_id=f'{layer}:{name}',
            expected_hash=hashlib.sha256(path.read_bytes()).hexdigest(), title=f"{TASK['paper']['title']} · {layer}",
            document_id='doc_' + source.lower(), source_content_hash=source, material_layer=layer)['id']

    def client(self, *scopes, projects=None):
        return self.ws.developer.save({'name': 'Agent', 'enabled': True, 'projects': projects or ['default', self.card_only],
                                       'connection_ids': [], 'scopes': list(scopes)})['id']

    def agent(self, *scopes, projects=None):
        identity = self.client(*scopes, projects=projects)
        return lambda method, **p: self.ws.developer.call(identity, method, p)


@pytest.fixture
def desk(tmp_path):
    made = Desk(tmp_path)
    yield made
    made.ws.close()


def walk(call, project='default'):
    """The first task as an Agent does it, each call made from the one before: (paper, page of entries, entry,
    evidence)."""
    paper = next(p for p in call('memo.paper_search', project=project, query=TASK['entry']['value'])['papers']
                 if p['paper_id'] == PAPER_ID)
    listed = call(**paper['next'][0])  # memo.card_entries
    found = next(e for e in listed['entries'] if e['field_path'] == TASK['entry']['field_path'])
    entry = call('memo.read_card_entry', project=project, paper_id=PAPER_ID, card_version_id=listed['card_version_id'],
                 entry_id=found['entry_id'])
    evidence = call(**next(n for n in entry['next'] if n['arguments']['anchor_id'] == ANCHOR))
    return paper, listed, entry, evidence


def table_4_section_3(call):
    """memo.read_entry_evidence of the anchor Table 4's comparison names in section 3, the entry found as an Agent finds
    it."""
    case = EXPECTED_B['table_4_comparison']
    listed = call('memo.card_entries', project='default', paper_id=PAPER_ID, card_version_id=VERSION_ID, limit=100)
    found = next(e for e in listed['entries'] if e['field_path'] == case['entry'])
    entry = call('memo.read_card_entry', project='default', paper_id=PAPER_ID, card_version_id=VERSION_ID,
                 entry_id=found['entry_id'])
    return call(**entry['next'][case['anchor']])


def unpack(call):
    return lambda method=None, arguments=None, **p: call(method or p.pop('method'), **(arguments or p))


def caption_above(text, at):
    start = text.rfind('Table ', 0, at)
    return text[start:start + 8]


# -- the first Agent task --

def test_an_agent_finds_the_entry_by_paper_and_its_place_in_the_table(desk):
    call = unpack(desk.agent('read'))
    paper, listed, entry, evidence = walk(call)
    assert (paper['source_sha256'], paper['title']) == (SOURCE, TASK['paper']['title'])
    assert paper['card'] == {'card_version_id': VERSION_ID, 'label': 'project_included',
                             'current_state': 'available', 'completion_status': 'complete'}
    assert set(paper['hit_layers']) == {'card', 'original', 'cleaned'} and 'key_data' in paper['reasons']
    assert (listed['card_version_id'], listed['label'], listed['current_state']) == (VERSION_ID, 'project_included', 'available')
    found = next(e for e in listed['entries'] if e['entry_id'] == ENTRY_ID)
    assert found['summary'] == TASK['entry']['summary'] and found['kind'] == 'key_data'
    # A summary is in no language of its own: the page puts its labels by field_path.
    assert not any(mark in e['summary'] for e in listed['entries'] for mark in '：；、')
    compared = next(e['summary'] for e in listed['entries'] if e['field_path'] == '/comparison_context/0')
    assert compared.startswith('object: 18-layer vs 34-layer nets on ImageNet | condition: ImageNet validation, 10-crop testing, '
                               'zero-padding shortcuts | groups: plain-18; plain-34; ResNet-18; ResNet-34 A | scale: ')
    assert {e['layer'] for e in paper['excerpts']} <= set(paper['hit_layers'])
    assert entry['ref'] == {'paper_id': PAPER_ID, 'card_version_id': VERSION_ID, 'entry_id': ENTRY_ID}
    assert entry['source_sha256'] == SOURCE and TASK['entry']['card_says'] in entry['raw_value']['sample']
    assert entry['anchors'] == [{'anchor_id': ANCHOR, 'scope': 'entry', 'quote': TASK['entry']['quote'], 'section_page': None}]
    # Read back in the paper: Table 3's row, in the excerpt of page 6 that holds Table 4 as well.
    wanted = WITH_PAPER['located']
    assert evidence['original_read'] and evidence['card_quote'] == TASK['entry']['quote'] and evidence['gaps'] == []
    place, = evidence['locations']
    assert place['artifact_id'] == desk.materials['default', wanted['layer']]
    assert (place['page'], place['status'], place['missing'], place['offset_unit']) == (
        wanted['page'], wanted['status'], wanted['missing'], 'unicode_code_point')
    assert [{'role': r['role'], 'text': place['text'][r['start']:r['end']]} for r in place['ranges']] == wanted['ranges']
    assert caption_above(place['text'], place['ranges'][0]['start']) == wanted['caption_above']
    assert wanted['also_in_the_excerpt'] in place['text']
    assert set(evidence['read_scope']['materials']) == {desk.materials['default', 'card'], place['artifact_id']}
    opened, = evidence['open']
    assert call(**opened)['text'] == place['text']
    # The 5.71 of Table 4 is another result, under another condition: each of its entries goes back to Table 4.
    for other in TASK['not_this_entry']:
        other_id = next(e['entry_id'] for e in listed['entries'] if e['field_path'] == other['field_path'])
        shown = call('memo.read_entry_evidence', project='default', paper_id=PAPER_ID, card_version_id=VERSION_ID,
                     entry_id=other_id, anchor_id=other['field_path'])
        there, = shown['locations']
        table = 'Table 4.' if 'Table 4' in other['why'] else 'Table 3.'
        assert there['status'] == 'table_cell_located' and caption_above(there['text'], there['ranges'][0]['start']) == table


def test_numbers_of_one_value_are_told_apart_by_their_table_and_row(desk):
    # Three key numbers of the card say 5.71: Table 3's ResNet-152, and Table 4's ResNet-34 B and PReLU-net.
    call = unpack(desk.agent('read'))

    def summaries(project):
        listed = call('memo.card_entries', project=project, paper_id=PAPER_ID, limit=100)['entries']
        return {e['field_path']: e['summary'] for e in listed}

    shown, card_only = summaries('default'), summaries(desk.card_only)
    assert [shown[path] for path in ('/key_data/6', '/key_data/2', '/key_data/5')] == [
        'Table 3 · ResNet-152 · top-5 error: 5.71%', 'Table 4 · ResNet-34 B · top-5 error (single model): 5.71%',
        'Table 4 · PReLU-net · top-5 error (single model): 5.71%']
    # A number the evidence places on no table reads as before, and so does every entry that is no number.
    assert shown['/key_data/4'] == card_only['/key_data/4'] == 'gain in mAP@[.5, .95] on COCO: 6.0 points'
    assert all(text == card_only[path] for path, text in shown.items() if not path.startswith('/key_data/'))
    # The table is worked out from the paper's text: not with only the card, whose own quote names the row.
    assert card_only['/key_data/6'] == 'ResNet-152 · top-5 error: 5.71%'
    # paper_search says an entry it shows as the directory does.
    paper = next(p for p in call('memo.paper_search', project='default', query='5.71', excerpts_per_paper=5)['papers']
                 if p['paper_id'] == PAPER_ID)
    said = [(e['field_path'], e['text']) for e in paper['excerpts'] if e.get('field_path') in shown]
    assert said and all(text == shown[path] for path, text in said) and any(' · ' in text for _, text in said)


def test_with_only_the_card_a_number_names_the_row_its_own_quote_gives(desk):
    # Without the paper's text a key number's row is the first cell of the table row the card quotes for it, and no
    # table is named, as none of these quotes names one: Table 4's ResNet-34 B is no longer read as Table 3's.
    call = unpack(desk.agent('read'))
    listed = call('memo.card_entries', project=desk.card_only, paper_id=PAPER_ID, limit=100)['entries']
    said = {e['field_path']: e['summary'] for e in listed}
    assert [said[path] for path in ('/key_data/6', '/key_data/2', '/key_data/5')] == [
        'ResNet-152 · top-5 error: 5.71%', 'ResNet-34 B · top-5 error (single model): 5.71%',
        'PReLU-net · top-5 error (single model): 5.71%']
    # A quote that is no table row names no row; a table only where the quote names it; a number is no row's name.
    assert said['/key_data/4'] == 'gain in mAP@[.5, .95] on COCO: 6.0 points'
    assert not any('Table' in text for path, text in said.items() if path.startswith('/key_data/'))
    assert quoted_place({'anchors': [{'quote': 'Table 3 gives 5.71% for ResNet-152'}]}) == ('Table 3', '')
    assert quoted_place({'anchors': [{'quote': '| 5.71 | 21.43 |'}]}) == ()
    # paper_search says an entry it shows as the directory does.
    paper, = call('memo.paper_search', project=desk.card_only, query='5.71', excerpts_per_paper=5)['papers']
    shown = [(e['field_path'], e['text']) for e in paper['excerpts'] if e.get('field_path') in said]
    assert shown and all(text == said[path] for path, text in shown) and any(' · ' in text for _, text in shown)


def place(quote, value='21.43'):
    return quoted_place({'raw_value': {'value': value, 'metric': 'top-1 error', 'unit': '%'}, 'anchors': [{'quote': quote}]})


def test_with_only_the_card_the_row_is_the_quoted_line_that_holds_the_number():
    # A quote of two table rows names the row whose cells hold the number, not its first line: 21.43 is ResNet-152's.
    two = '| ResNet-50 | 22.85 | 6.71 |\n| ResNet-152 | 21.43 | 5.71 |'
    assert place(two) == ('', 'ResNet-152') and place(two, '6.71') == ('', 'ResNet-50')
    entry = {'kind': 'key_data', 'raw_value': {'value': '21.43', 'metric': 'top-1 error', 'unit': '%'},
             'anchors': [{'quote': two}], 'evidence': []}
    assert summary(entry, {'card': ['card']}) == 'ResNet-152 · top-1 error: 21.43%'
    # A header or a separator line is no row of the number.
    assert place('| model | top-1 err. | top-5 err. |\n|---|---|---|\n| ResNet-152 | 21.43 | 5.71 |') == ('', 'ResNet-152')
    assert place('|---|---|---|\n| ResNet-152 | 21.43 | 5.71 |') == ('', 'ResNet-152')
    # A number on no line, on two, or only inside another number names no row.
    assert place(two, '4.49') == () and place('| A | 21.43 |\n| B | 21.43 |') == () and place('| ResNet-152 | 121.43 |') == ()


def test_with_only_the_card_the_table_is_the_one_its_quote_names_whole():
    assert place('Table 3 gives 21.43% top-1 error.') == ('Table 3', '')
    # Of two tables the quote does not say which holds the number.
    assert place('Unlike Table 2, Table 3 gives 21.43% top-1 error.') == ()
    # A table's number is taken whole; one table named twice is one table.
    assert place('Table 3.1 gives 21.43%.') == ('Table 3.1', '') and place('Table S1 lists 21.43%') == ('Table S1', '')
    assert place('Table 3. Error rates; Table 3 gives 21.43') == ('Table 3', '') and place('见表 3，21.43%') == ('表 3', '')


def test_no_answer_names_a_file_of_this_computer(desk, tmp_path):
    # What an Agent reads of the paper goes through the tools, which note it (original_read); a material's path in an
    # answer would let it read the file past them.
    call = unpack(desk.agent('read'))
    paper, listed, entry, evidence = walk(call)
    answers = [paper, listed, entry, evidence, *(call(**c) for c in evidence['open'] + paper['next']
                                                 if c['method'] == 'memo.read_evidence')]
    assert evidence['open'] and 'path' not in answers[-1]
    folders = [str(f).casefold() for f in (tmp_path, tmp_path.resolve(), SAMPLES)]
    assert not [s for answer in answers for s in strings(answer) if any(f in s.casefold() for f in folders)]


def strings(value):
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, list):
        return [s for v in value for s in strings(v)]
    return [value] if isinstance(value, str) else []


def test_with_only_the_card_the_paper_is_not_read(desk):
    call = unpack(desk.agent('read'))
    said = CARD_ONLY['methods']
    card = desk.materials[desk.card_only, 'card']
    for wanted in said['memo.paper_search']:
        found = call('memo.paper_search', project=desk.card_only, query=wanted['query'])
        if 'papers' in wanted:
            assert found['papers'] == wanted['papers']
            continue
        paper, = found['papers']
        assert paper['hit_layers'] == wanted['hit_layers'] and paper['reasons'] == wanted['reasons']
        assert set(wanted['gaps_include']) <= set(paper['gaps'])
        assert {e['evidence_id'] for e in paper['excerpts']} <= evidence_ids(desk, card)
        assert {e['layer'] for e in paper['excerpts']} == {wanted['excerpts_from']}
        # A hit in the card is the entry it is in, said as the directory says it, not the card's own lines.
        assert {k: paper['excerpts'][0][k] for k in wanted['first_excerpt']} == wanted['first_excerpt']
        assert not any(word in json.dumps(found) for word in wanted['not_in_the_answer'])
    paper, listed, entry, evidence = walk(call, desk.card_only)
    entries = said['memo.card_entries']
    assert (listed['card_version_id'], listed['label'], listed['current_state']) == (
        entries['card_version_id'], entries['label'], entries['current_state'])
    assert len(listed['entries']) == entries['entries'] and sum(e['kind'] == 'comparison' for e in listed['entries']) == entries['comparisons']
    # The card's entries are what they are with the paper's text in the project, but for the evidence the version
    # worked out from that text, and the table a key number's summary names from it.
    _, with_paper, with_paper_entry, _ = walk(call)
    assert {e['evidence_count'] for e in listed['entries']} == {entries['evidence_count']}
    assert any(e['evidence_count'] for e in with_paper['entries']) and entries['otherwise_as_with_card_and_paper']
    assert listed['entries'] == [dict(e, evidence_count=entries['evidence_count'], summary=re.sub(r'^Table \d+ · ', '', e['summary']))
                                 for e in with_paper['entries']]
    one = said['memo.read_card_entry']
    assert entry['ref']['entry_id'] == one['entry_id'] and entry['evidence'] == one['evidence'] and with_paper_entry['evidence']
    assert {k: v for k, v in entry.items() if k not in ('next', 'lineage', 'evidence')} == {
        k: v for k, v in with_paper_entry.items() if k not in ('next', 'lineage', 'evidence')}
    wanted = said['memo.read_entry_evidence']
    assert evidence == {'ref': entry['ref'], 'anchor_id': wanted['anchor_id'], 'card_quote': wanted['card_quote'],
                        'original_read': wanted['original_read'], 'locations': wanted['locations'], 'gaps': wanted['gaps'],
                        'read_scope': {'materials': [desk.materials[desk.card_only, layer] for layer in wanted['read_scope']]},
                        'open': wanted['open']}


def test_an_anchor_with_no_quote_reads_nothing_of_the_paper(desk):
    call = unpack(desk.agent('read'))
    wanted = WITH_PAPER['no_quote']
    listed = call('memo.card_entries', project='default', paper_id=PAPER_ID)
    entry_id = next(e['entry_id'] for e in listed['entries'] if e['field_path'] == wanted['field_path'])
    shown = call('memo.read_entry_evidence', project='default', paper_id=PAPER_ID, card_version_id=VERSION_ID,
                 entry_id=entry_id, anchor_id=wanted['anchor_id'])
    assert (shown['original_read'], shown['locations'], shown['gaps']) == (wanted['original_read'], wanted['locations'], wanted['gaps'])
    assert shown['read_scope'] == {'materials': [desk.materials['default', layer] for layer in wanted['read_scope']]}


def evidence_ids(desk, artifact_id):
    with desk.ws.store.read() as db:
        return {r[0] for r in db.execute('SELECT id FROM chunks WHERE artifact_id=?', (artifact_id,))}


def test_a_number_the_card_left_out_is_found_in_its_own_table(desk):
    call = unpack(desk.agent('read'))
    paper, = call('memo.paper_search', project='default', query='28.07')['papers']
    assert 'original_text' in paper['reasons'] and 'card' not in paper['hit_layers']
    shown = paper['excerpts'][0]['text']
    # Table 4's rows under its own header; nothing of Table 3, which stands above it on the same page.
    assert '| VGG-16 | 28.07 | 9.33 |' in shown and shown.startswith('| method |') and '21.43' not in shown


def test_each_search_excerpt_opens_its_own_version_in_the_project(desk):
    call = desk.agent('read')
    paper = call('memo.paper_search', project='default', query=TASK['entry']['value'],
                 excerpts_per_paper=5)['papers'][0]
    excerpts = paper['excerpts']
    assert len(excerpts) > 1
    assert excerpts[0]['open'] in paper['next']
    for excerpt in excerpts:
        action = excerpt['open']
        read = call(action['method'], **action['arguments'])
        assert read['id'] == excerpt['evidence_id'] and read['material_layer'] == excerpt['layer']
        assert action['arguments'] == {'project': 'default', 'evidence_id': read['id'],
                                       'expected_hash': read['content_hash']}
        assert read['open'] == action


def test_a_paper_with_many_hits_takes_no_other_papers_place(desk):
    other = hashlib.sha256((SAMPLES / 'paper2/paper.md').read_bytes()).hexdigest().upper()
    desk.add('default', 'cleaned', 'paper2/paper.md', source=other)
    desk.add('default', 'card', 'paper2/card.md', source=other)
    call = unpack(desk.agent('read'))
    found = call('memo.paper_search', project='default', query='residual networks top-1 err', paper_limit=2, excerpts_per_paper=1)
    assert len(found['papers']) == 2 and not found['truncated'] and found['request'] == {'paper_limit': 2, 'excerpts_per_paper': 1}
    assert all(len(p['excerpts']) == 1 for p in found['papers'])
    second = next(p for p in found['papers'] if p['paper_id'] != PAPER_ID)
    # Its card is no version the library registered.
    assert second['card'] is None and 'card_unavailable' in second['gaps']
    assert call('memo.paper_search', project='default', query='residual networks top-1 err', paper_limit=1)['truncated']
    assert len(call('memo.paper_search', project='default', query='residual', paper_limit=1.0)['papers']) == 1
    # The request's numbers change no setting: the next call has the defaults again.
    assert call('memo.paper_search', project='default', query='residual')['request'] == {'paper_limit': 8, 'excerpts_per_paper': 2}


# -- versions and cursors --

def test_pages_keep_the_version_the_first_page_named(desk):
    desk.add('default', 'card', 'cards/a.md')  # version 1 in the project as well
    identity = desk.client('read')
    call = unpack(lambda method, **p: desk.ws.developer.call(identity, method, p))
    first = call('memo.card_entries', project='default', paper_id=PAPER_ID, limit=5)
    assert first['card_version_id'] == VERSION_ID  # the latest the project holds
    pages, cursor = [first], first['next_cursor']
    while cursor:
        pages.append(call('memo.card_entries', project='default', paper_id=PAPER_ID, cursor=cursor))
        cursor = pages[-1]['next_cursor']
    whole = call('memo.card_entries', project='default', paper_id=PAPER_ID, limit=100)['entries']
    assert [e for page in pages for e in page['entries']] == whole and {p['card_version_id'] for p in pages} == {VERSION_ID}
    older = call('memo.card_entries', project='default', paper_id=PAPER_ID, card_version_id=FIRST_VERSION, limit=100)['entries']
    assert (sum(e['kind'] == 'comparison' for e in older), sum(e['kind'] == 'comparison' for e in whole)) == (5, 4)
    cursor = first['next_cursor']
    body, check = cursor.split('.')
    for wrong, p in ((body + '.' + '0' * 16, {}), (cursor, {'card_version_id': FIRST_VERSION})):
        with pytest.raises(ValueError, match='^CURSOR_INVALID$'):
            call('memo.card_entries', project='default', paper_id=PAPER_ID, cursor=wrong, **p)
    with pytest.raises(ValueError, match='^CURSOR_INVALID$'):
        desk.ws.developer.call(desk.client('read'), 'memo.card_entries', {'project': 'default', 'paper_id': PAPER_ID, 'cursor': cursor})
    with pytest.raises(ValueError, match='^CARD_VERSION_NOT_FOUND$'):
        call('memo.card_entries', project=desk.card_only, paper_id=PAPER_ID, card_version_id=FIRST_VERSION)


def test_an_entry_tells_only_of_versions_the_project_holds(desk):
    desk.add('default', 'card', 'cards/a.md')
    call = unpack(desk.agent('read'))
    inherited = next(e['entry_id'] for e in call('memo.card_entries', project='default', paper_id=PAPER_ID, limit=100)['entries']
                     if e['field_path'] == '/research_question')
    read = lambda project: call('memo.read_card_entry', project=project, paper_id=PAPER_ID, card_version_id=VERSION_ID,
                                entry_id=inherited)['lineage']
    assert read('default')['inherited_from']['card_version_id'] == FIRST_VERSION and read('default')['matched']
    assert read(desk.card_only) == {'inherited_from': None, 'match_basis': None, 'matched': [], 'candidates': []}
    # With both cards but not the paper's text: the parent, and no pairs of the evidence it is not given.
    desk.add(desk.card_only, 'card', 'cards/a.md')
    assert read(desk.card_only)['inherited_from']['card_version_id'] == FIRST_VERSION and read(desk.card_only)['matched'] == []


def test_a_card_is_the_first_version_its_bytes_were_registered_as(desk):
    listed = desk.versions / SOURCE.lower() / 'paper.json'
    paper = json.loads(listed.read_text(encoding='utf-8'))
    # Another job wrote the same bytes as card b.md, and the library registered them again as revision 3.
    again = dict(next(v for v in paper['versions'] if v['card_version_id'] == VERSION_ID), revision=3,
                 card_version_id='0' * 64, job_id='another-job', parent_card_version_id=VERSION_ID)
    listed.write_text(json.dumps(dict(paper, versions=paper['versions'] + [again])), encoding='utf-8')
    call = unpack(desk.agent('read'))
    assert call('memo.card_entries', project='default', paper_id=PAPER_ID)['card_version_id'] == VERSION_ID
    with pytest.raises(ValueError, match='^CARD_VERSION_NOT_FOUND$'):
        call('memo.card_entries', project='default', paper_id=PAPER_ID, card_version_id='0' * 64)


def test_a_project_that_holds_the_older_version_reads_only_it(desk):
    # The library has two versions of the card, version 2 the current one. This project took card a.md (version 1)
    # from its job, and the paper's text: the four reads give version 1 only, and version 2 is not found in it.
    old = desk.ws.project_save('Version 1 only')['id']
    card = SAMPLES / 'cards' / 'a.md'
    material = desk.ws.index.add_library_file(
        old, path=card, root=SAMPLES, external_id='card:cards/a.md', title='card', material_layer='card',
        expected_hash=hashlib.sha256(card.read_bytes()).hexdigest(), document_id='doc_' + SOURCE.lower(),
        source_content_hash=SOURCE, job_id=next(v['job_id'] for v in VERSIONS if v['revision'] == 1))
    for layer, name in (('cleaned', 'paper.md'), ('original', 'paper.raw.md')):
        desk.add(old, layer, name)
    held = desk.ws.paper_reading.held(old, SOURCE, [material])
    assert (held['card_version_id'], held['matched_by'], held['readable_history']) == (
        FIRST_VERSION, 'job_and_card_hash', [{'card_version_id': FIRST_VERSION, 'revision': 1}])
    assert CardEntryIndex(desk.ws).build(old)['versions'] == [[SOURCE, FIRST_VERSION]]
    call = unpack(desk.agent('read', projects=[old]))
    located = 0
    # zero-padding is in a comparison of each version, 5.71 in a key number of each.
    for query in ('zero-padding', '5.71'):
        paper, = call('memo.paper_search', project=old, query=query, excerpts_per_paper=5)['papers']
        named = [e for e in paper['excerpts'] if 'entry_id' in e]
        assert paper['card']['card_version_id'] == FIRST_VERSION and named
        assert {e['card_version_id'] for e in named} == {FIRST_VERSION}
        listed = call(**paper['next'][0])  # memo.card_entries
        assert (listed['card_version_id'], listed['current_state']) == (FIRST_VERSION, 'available')
        for shown in named:
            assert shown['entry_id'] in {e['entry_id'] for e in listed['entries']}
            entry = call('memo.read_card_entry', project=old, paper_id=PAPER_ID, card_version_id=FIRST_VERSION,
                         entry_id=shown['entry_id'])
            assert entry['ref']['card_version_id'] == FIRST_VERSION
            for step in entry['next']:  # a comparison has no anchor of its own
                evidence = call(**step)  # memo.read_entry_evidence
                assert evidence['ref']['card_version_id'] == FIRST_VERSION
                assert {place['card_version_id'] for place in evidence['locations']} <= {FIRST_VERSION}
                located += len(evidence['locations'])
    assert located
    for method, more in (('memo.card_entries', {}), ('memo.read_card_entry', {'entry_id': ENTRY_ID}),
                         ('memo.read_entry_evidence', {'entry_id': ENTRY_ID, 'anchor_id': ANCHOR})):
        with pytest.raises(ValueError, match='^CARD_VERSION_NOT_FOUND$'):
            call(method, project=old, paper_id=PAPER_ID, card_version_id=VERSION_ID, **more)


# -- grants --

def test_a_project_s_name_in_place_of_its_id_is_no_project(desk):
    # An Agent that passes the name capabilities shows beside the id is told no project has that id, and asks
    # capabilities again. Any other project it may not read is denied, whether there is one or not.
    call = desk.agent('read')
    name = next(p['name'] for p in call('memo.capabilities')['visible']['projects'] if p['id'] == desk.card_only)
    other = desk.ws.project_save('Elsewhere')['id']
    for project, code in ((name, 'PROJECT_NOT_FOUND'), (name.upper(), 'PROJECT_NOT_FOUND'), (other, 'CLIENT_PROJECT_DENIED'),
                          ('Elsewhere', 'CLIENT_PROJECT_DENIED'), ('nope', 'CLIENT_PROJECT_DENIED')):
        with pytest.raises(ValueError, match=f'^{code}$'):
            call('memo.paper_search', project=project, query='5.71')
    assert call('memo.paper_search', project=desk.card_only, query='5.71')['papers']
    # Once the project is taken from the client, its name is denied as its id is.
    narrow = desk.client('read', projects=['default'])
    for project in (desk.card_only, name):
        with pytest.raises(ValueError, match='^CLIENT_PROJECT_DENIED$'):
            desk.ws.developer.call(narrow, 'memo.paper_search', {'project': project, 'query': '5.71'})


def test_a_client_given_every_project_reads_those_made_later_too(desk):
    # The settings page's normal mode gives an Agent every project with one switch: projects ['*'], saved as it is.
    identity = desk.client('read', 'events', projects=['*'])
    call = lambda method, **p: desk.ws.developer.call(identity, method, p)
    later = desk.ws.project_save('Made later')['id']
    every = {p['id'] for p in desk.ws.store.list('project')}
    assert {'default', desk.card_only, later} <= every and desk.ws.store.get('developer_client', identity)['projects'] == ['*']
    assert {p['id'] for p in call('memo.capabilities')['visible']['projects']} == every
    assert {p['id'] for p in call('memo.projects')['projects']} == every
    assert {e['project'] for e in call('memo.events')['events']} == {'default', desk.card_only}  # the projects with material
    assert call('memo.paper_search', project=desk.card_only, query='5.71')['papers']
    assert not call('memo.paper_search', project=later, query='5.71')['papers']
    # A name in place of an id, and an id no project has, are answered as for a client that lists its projects.
    for project, code in (('Made later', 'PROJECT_NOT_FOUND'), ('nope', 'CLIENT_PROJECT_DENIED'), ('*', 'CLIENT_PROJECT_DENIED')):
        with pytest.raises(ValueError, match=f'^{code}$'):
            call('memo.paper_search', project=project, query='5.71')
    # '*' stands alone: beside a project it is no project's id.
    with pytest.raises(ValueError, match='^PROJECT_NOT_FOUND$'):
        desk.client('read', projects=['*', 'default'])
    narrow = desk.client('read', 'events', projects=['default'])
    assert {e['project'] for e in desk.ws.developer.call(narrow, 'memo.events', {})['events']} == {'default'}


@pytest.mark.parametrize('change, code', [('switched_off', 'CLIENT_DISABLED_OR_UNKNOWN'), ('read_taken', 'CLIENT_SCOPE_DENIED:read'),
                                          ('project_taken', 'CLIENT_PROJECT_DENIED'), ('paper_taken_out', 'PAPER_NOT_FOUND')])
def test_what_was_read_before_a_grant_changed_is_not_read_after(desk, change, code):
    identity = desk.client('read', 'events')
    call = lambda method, **p: desk.ws.developer.call(identity, method, p)
    paper, listed, entry, evidence = walk(unpack(call))
    first = call('memo.card_entries', project='default', paper_id=PAPER_ID, limit=5)
    saved = desk.ws.store.get('developer_client', identity)
    grant = {k: saved[k] for k in ('name', 'enabled', 'projects', 'connection_ids', 'scopes')}
    if change == 'paper_taken_out':
        for artifact in desk.ws.store.list('artifact', 'default'):
            desk.ws.store.put('artifact', artifact['id'], 'default', dict(artifact, state='unavailable'))
    else:
        grant.update({'switched_off': {'enabled': False}, 'read_taken': {'scopes': ['events']},
                      'project_taken': {'projects': [desk.card_only]}}[change])
        desk.ws.developer.save(grant, identity, saved['revision'])
    ref = entry['ref']
    for method, p in (('memo.card_entries', {'paper_id': PAPER_ID, 'cursor': first['next_cursor']}),
                      ('memo.read_card_entry', ref), ('memo.read_entry_evidence', dict(ref, anchor_id=ANCHOR))):
        with pytest.raises(ValueError, match=f'^{code}$'):
            call(method, project='default', **p)
    if change == 'paper_taken_out':
        assert call('memo.paper_search', project='default', query='5.71')['papers'] == []


def test_capabilities_say_what_the_client_sees_and_what_it_may_not_do(desk):
    able = desk.ws.developer.call(desk.client('read'), 'memo.capabilities')
    assert able['api_version'] == VERSION and set(READ_METHODS) <= set(able['methods'])
    assert able['guide'] == {'file': 'MEMORIVE_AGENT.md', 'location': 'integrations/developer/MEMORIVE_AGENT.md',
                             'available': (developer_folder() / 'MEMORIVE_AGENT.md').is_file()}
    assert [(p['id'], p['papers'], p['connections']) for p in able['visible']['projects']] == [('default', 1, 0), (desk.card_only, 1, 0)]
    assert able['next'] == [] and {u['method'] for u in able['unavailable']} == {m for m, s in METHOD_SCOPE.items() if s != 'read'}
    # Without read access the reading methods are what it may not do, and why.
    narrow = desk.ws.developer.call(desk.client('events'), 'memo.capabilities')
    told = {u['method']: u for u in narrow['unavailable']}
    assert not set(READ_METHODS) & set(narrow['methods']) and told['memo.paper_search']['reason'] == 'scope_not_granted:read'
    assert f"'read' permission in {WHERE_GRANTED}" in told['memo.paper_search']['how']
    # Nor does it count papers it may not read.
    assert {p['papers'] for p in narrow['visible']['projects']} == {0} and narrow['next'] == []
    # A project taken away from under the grant: nothing to see, and what to ask the user.
    gone = desk.ws.project_save('Gone')['id']
    alone = desk.client('read', projects=[gone])
    with desk.ws.store.tx() as db:
        db.execute("DELETE FROM objects WHERE kind='project' AND id=?", (gone,))
    empty = desk.ws.developer.call(alone, 'memo.capabilities')
    assert empty['visible'] == {'projects': []} and empty['next'][0]['method'] == 'memo.capabilities'
    assert 'project' in empty['next'][0]['why']


# -- what is published --

def test_start_view_serves_the_shipped_skill_guide_with_the_same_project_scope(desk):
    desk.ws.has_card_writer = lambda: False
    client = desk.client('read', projects=['default'])
    call = desk.ws.developer.call
    full = call(client, 'memo.capabilities')
    start = call(client, 'memo.capabilities', {'view': 'start'})
    assert start['visible'] == full['visible'] and [p['id'] for p in start['visible']['projects']] == ['default']
    assert start['answer_style'] == full['answer_style'] and start['scopes'] == full['scopes']
    assert start['automation'] == full['automation'] and 'card_writer' not in start
    writer = desk.agent('read', 'automation', 'model')('memo.capabilities', view='start')['card_writer']
    assert writer['status'] == 'unassigned' and writer['setup_command'][-1] == '--setup-card-cli'
    assert 'methods' not in start and 'text' not in full['guide']
    guide = developer_folder().parent / 'skills/memo-research/references/using-memorive.md'
    assert start['guide']['text'] == guide.read_text(encoding='utf-8')


def test_the_guide_names_what_the_program_serves():
    guide = developer_folder() / 'MEMORIVE_AGENT.md'
    if not guide.is_file():
        pytest.skip('the guide is not in this checkout yet')
    text = guide.read_text(encoding='utf-8')
    named = {'memo.' + name for name in re.findall(r'\bmemo[._]([a-z][a-z_]*)', text)}
    assert named and named <= set(SCHEMAS), sorted(named - set(SCHEMAS))
    # It names the API version it is written for; that line once stayed behind a new version.
    assert f'API {VERSION}.' in text
    # The guide sends the user to the settings the program's own answers name.
    assert ' › '.join(WHERE_GRANTED.removeprefix('Memorive: ').split(', ')) in text


def test_the_schema_file_is_what_the_program_serves():
    published = json.loads((developer_folder() / 'api-v1.schema.json').read_text(encoding='utf-8'))
    assert published['api_version'] == VERSION
    assert published['methods'] == SCHEMAS and published['permissions'] == METHOD_SCOPE


# -- the first task over MCP --

def test_a_registered_agent_does_the_first_task_over_mcp(desk):
    """The program an Agent starts (agent_entry.py --client --mcp), spoken to in JSON-RPC lines: the same task, and the
    same paper, version, entry, source and ranges as the client reads in the program itself."""
    identity = desk.client('read')
    process = subprocess.Popen([sys.executable, '-X', 'utf8', str(ENTRY_POINT), '--workspace', str(desk.ws.store.root),
                                '--client', identity, '--mcp'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                               encoding='utf-8', env=dict(os.environ, PYTHONUTF8='1'))
    number = 0

    def ask(method, **params):
        nonlocal number
        number += 1
        process.stdin.write(json.dumps({'jsonrpc': '2.0', 'id': number, 'method': method, 'params': params}) + '\n')
        process.stdin.flush()
        said = json.loads(process.stdout.readline())
        assert said['id'] == number and 'error' not in said, said
        return said['result']

    def tool(method=None, arguments=None, **p):
        result = ask('tools/call', name=(method or p.pop('method')).replace('.', '_'), arguments=arguments or p)
        assert not result['isError'], result
        return json.loads(result['content'][0]['text'])

    try:
        ask('initialize', protocolVersion='2025-06-18', capabilities={}, clientInfo={'name': 'test', 'version': '1'})
        process.stdin.write(json.dumps({'jsonrpc': '2.0', 'method': 'notifications/initialized'}) + '\n')
        tools = {t['name']: t for t in ask('tools/list')['tools']}
        for method in READ_METHODS:
            hints = tools[method.replace('.', '_')]['annotations']
            assert hints['readOnlyHint'] and not hints['openWorldHint'] and not hints['destructiveHint']
        able = tool('memo.capabilities')
        assert able['guide']['location'] == 'integrations/developer/MEMORIVE_AGENT.md' and able['visible']['projects'][0]['papers'] == 1
        over_mcp = walk(tool)
        section_3 = table_4_section_3(tool)
    finally:
        process.stdin.close()
        assert process.wait(60) == 0
    # Table 4's comparison names section 3 for its condition: over MCP the Agent opens the place a direct call opens.
    own_section_3 = table_4_section_3(unpack(lambda method, **p: desk.ws.developer.call(identity, method, p)))
    assert [(p['page'], p['evidence_id'], p['ranges']) for p in section_3['locations']] == [
        (p['page'], p['evidence_id'], p['ranges']) for p in own_section_3['locations']]
    assert [p['page'] for p in section_3['locations']] == [EXPECTED_B['table_4_comparison']['page']]
    paper, listed, entry, evidence = over_mcp
    _, _, own_entry, own_evidence = walk(unpack(lambda method, **p: desk.ws.developer.call(identity, method, p)))
    assert (paper['paper_id'], listed['card_version_id'], entry['ref']['entry_id']) == (PAPER_ID, VERSION_ID, ENTRY_ID)
    assert (entry['ref'], entry['source_sha256'], entry['raw_value'], entry['anchors']) == (
        own_entry['ref'], own_entry['source_sha256'], own_entry['raw_value'], own_entry['anchors'])
    place, = evidence['locations']
    own_place, = own_evidence['locations']
    assert (place['evidence_id'], place['ranges'], place['source_sha256']) == (
        own_place['evidence_id'], own_place['ranges'], own_place['source_sha256'])
