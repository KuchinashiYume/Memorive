"""The entries of a project's cards as its search reads them (research/ranking/research_fields.py), and the project's
card entry index (research/workspace/card_entry_index.py), built when the library adds files (library_bridge.py) and
by a rebuild (rebuild.py). On the samples of tests/samples/card_entries, whose README says what each is for; what a
search should find comes from expected.json and the cards as written. No model is asked.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
import yaml

from memorive.research.ranking import research_fields
from memorive.research.ranking.research_fields import entry_leaves
from memorive.research.workspace import card_entry_index, library_bridge
from memorive.research.workspace.card_entry_index import CardEntryIndex
from memorive.research.workspace.rebuild import run
from tests.card_entries_samples import EXPECTED, FIRST_AGENT_TASK as TASK, SAMPLES, SOURCE_SHA256 as SOURCE
from tests.test_card_entry_access import PAPER_ID, VERSIONS, Desk, unpack

V1, V2 = (next(v['card_version_id'] for v in VERSIONS if v['revision'] == n) for n in (1, 2))
TEXT = {'cleaned': 'paper.md', 'original': 'paper.raw.md'}


@pytest.fixture
def desk(tmp_path):
    """The projects of test_card_entry_access.py ('default': card b.md and the paper's text; another with b.md only)
    and 'Version 1': card a.md and the paper's text."""
    made = Desk(tmp_path)
    made.root = tmp_path
    made.first = made.ws.project_save('Version 1')['id']
    for layer, name in {'card': 'cards/a.md', **TEXT}.items():
        made.materials[made.first, layer] = made.add(made.first, layer, name)
    yield made
    made.ws.close()


def card_rows(desk, project, query):
    """The rows of the project's cards a search for the query finds."""
    config = dict(desk.ws.weights.settings(project)['config'], embedding_profile_ref=None)
    found = desk.ws.index.search(query, project, limit=60, policy_config=config, record=False, local=True)['results']
    return [r for r in found if r['material_layer'] == 'card']


def entry_of(rows, place):
    return [r for r in rows if (r['card_field'] or {}).get('value_locator') == place]


def entry_ids(version):
    record = json.loads((SAMPLES / 'card_versions' / f'version-{version}.json').read_text(encoding='utf-8'))
    return {e['field_path']: e['entry_id'] for e in record['entries']}


def tables(desk, project):
    with desk.ws.store.read() as db:
        return {name: [tuple(r) for r in db.execute(f'SELECT * FROM {name} WHERE project_id=? ORDER BY rowid', (project,))]
                for name in card_entry_index.NAMES}


def a_card_with(desk, change):
    """cards/a.md with its front matter changed by change(fields), written next to the desk's data."""
    _, head, body = (SAMPLES / 'cards/a.md').read_text(encoding='utf-8').split('---\n', 2)
    fields = yaml.safe_load(head)
    change(fields)
    path = desk.root / 'variant' / 'card.md'
    path.parent.mkdir(exist_ok=True)
    path.write_text('---\n' + yaml.safe_dump(fields, allow_unicode=True, sort_keys=False) + '---\n' + body, encoding='utf-8')
    return path


def add_card(desk, project, path):
    return desk.ws.index.add_library_file(
        project, path=path, root=path.parent, external_id='card:' + str(path), title='variant',
        expected_hash=hashlib.sha256(path.read_bytes()).hexdigest(), document_id='doc_' + SOURCE.lower(),
        source_content_hash=SOURCE, material_layer='card')['id']


class Library:
    """The two calls library_bridge.py makes to the library, offering files of the sample paper made by one job."""

    def __init__(self, files, job_id):
        self.records = {f'{kind}:{name}': {
            'artifact_kind': kind, 'private_path': str(SAMPLES / name), 'artifact_root': str(SAMPLES),
            'content_sha256': hashlib.sha256((SAMPLES / name).read_bytes()).hexdigest().upper(),
            'source_content_sha256': SOURCE, 'job_id': job_id, 'row': {'display_name': name, 'status': 'done'}}
            for kind, name in files.items()}

    def core_artifacts(self):
        return self.records

    def resolve_core_private_artifact(self, artifact_id):
        return Path(self.records[artifact_id]['private_path'])


def library_add(desk, project, files, job_id='sample-job-b'):
    library_bridge.bind(desk.ws, Library(files, job_id))
    listed = desk.ws.library_list()['items']
    return desk.ws.library_add(project, [{'id': item['id'], 'content_hash': item['content_hash']} for item in listed])


# -- the search reads a card by its entries --

@pytest.mark.parametrize('card', ['cards/a.md', 'cards/b.md'])
def test_a_word_of_one_comparison_finds_that_comparison_whole(desk, card):
    project = desk.first if card == 'cards/a.md' else 'default'
    compared = EXPECTED['cards'][card]['comparisons']
    for place, wanted in compared.items():
        theirs = {w for other, said in compared.items() if other != place for w in said['own_words']}
        for word in wanted['own_words']:
            row, = entry_of(card_rows(desk, project, word), place)
            assert row['card_field']['field_path'] == 'comparison_context/object'
            assert set(wanted['groups']) <= set(row['text'].split('\n'))
            assert [w for w in theirs - set(wanted['own_words']) if w in row['text']] == []


def test_a_key_number_is_found_by_its_sample_and_stat_lines(desk):
    wanted = EXPECTED['cards']['cards/a.md']['key_data']['/key_data/0']
    row, = entry_of(card_rows(desk, desk.first, 'ResNet-152 10-crop testing'), '/key_data/0')
    # The parts the card marks as not given (the subprocess and the comparator here) are left out.
    assert row['text'].split('\n') == [
        wanted['metric'], wanted['value'], wanted['unit'],
        'sample/control: ResNet-152 | phase/time: ImageNet validation, 10-crop testing', 'stat_type: single value']
    assert (row['card_field']['field_path'], row['card_field']['source_coverage']) == ('key_data/0/metric', 'item_anchor')
    # Two quotes of one passage are two anchors; the passage is looked up once.
    results, = entry_of(card_rows(desk, desk.first, 'ResNet-101 VGG-16 COCO'), '/key_results')
    same = EXPECTED['cards']['cards/a.md']['same_passage_two_quotes']
    assert [a['quote'] for a in results['card_field']['anchors'] if a['chunk_id'].endswith(same['chunk'])] == same['quotes']
    assert len(results['card_field']['source_refs']) == len(set(results['card_field']['source_refs']))


def test_a_paper_found_by_a_word_of_its_card_names_the_entry(desk):
    call = unpack(desk.agent('read', projects=['*']))
    paper, = call('memo.paper_search', project='default', query='zero-padding', excerpts_per_paper=5)['papers']
    shown = [e for e in paper['excerpts'] if e['layer'] == 'card']
    assert shown[0]['field_path'] == '/comparison_context/0' and shown[0]['entry_id'] == entry_ids(2)['/comparison_context/0']
    assert 'comparison_context' in paper['reasons']


def test_a_card_s_entries_find_its_paper_when_the_excerpts_do_not(desk, monkeypatch):
    # One search gives 24 papers at most, and a card's rows may rank below the paper's other passages: the entries
    # the card entry index finds still find the paper, each shown as its own row, which memo.read_evidence opens.
    call = unpack(desk.agent('read', projects=['*']))
    call('memo.paper_search', project='default', query='zero-padding')  # a search makes the card's rows
    monkeypatch.setattr(desk.ws.index, 'search', lambda *args, **kwargs: {'results': []})
    paper, = call('memo.paper_search', project='default', query='zero-padding', excerpts_per_paper=5)['papers']
    named = [e for e in paper['excerpts'] if 'entry_id' in e]
    assert paper['hit_layers'] == ['card'] and named and len(named) == len(paper['excerpts'])
    assert {e['card_version_id'] for e in named} == {V2} and 'comparison_context' in paper['reasons']
    for shown in named:
        assert shown['entry_id'] == entry_ids(2)[shown['field_path']]
        assert 'zero-padding' in call('memo.read_evidence', project='default', evidence_id=shown['evidence_id'])['text']

def test_a_word_of_the_card_s_title_finds_the_entries_it_stands_beside(desk):
    # Each excerpt carries its material's title ("... · card"); 'card' is in no entry. The card's rows it finds are
    # shown as the entries they are of, and the next step opens the first of them.
    call = unpack(desk.agent('read', projects=['*']))
    for project in (desk.card_only, 'default'):
        paper, = call('memo.paper_search', project=project, query='card')['papers']
        assert paper['hit_layers'] == ['card'] and paper['excerpts']
        assert all(e['card_version_id'] == V2 and e['entry_id'] == entry_ids(2)[e['field_path']] for e in paper['excerpts'])
        assert {e['field_path'].split('/')[1] for e in paper['excerpts']} <= set(paper['reasons'])
        opening = paper['next'][1]
        assert opening['method'] == 'memo.read_evidence'
        assert opening['arguments']['evidence_id'] == paper['excerpts'][0]['evidence_id'] and call(**opening)['text']

def test_a_caption_the_card_quotes_finds_its_entries_with_only_the_card(desk):
    # The first condition's second anchor quotes Table 3's caption; it says 'Table 3' in no part of its own, so only
    # that quote finds it. The COCO condition stands on the COCO sentence alone (b.md names each anchor's items).
    call = unpack(desk.agent('read', projects=['*']))
    paper, = call('memo.paper_search', project=desk.card_only, query='Table 3', excerpts_per_paper=5)['papers']
    assert paper['hit_layers'] == ['card'] and paper['excerpts'][0]['field_path'] == '/boundary_conditions/0'
    assert 'boundary_conditions' in paper['reasons'] and call(**paper['next'][1])['text']
    index = CardEntryIndex(desk.ws)
    found = {h['field_path']: h for h in index.search(desk.card_only, 'Table 3')}
    assert found['/boundary_conditions/0']['matched'] == ['/anchors/1/quote'] and '/boundary_conditions/1' not in found
    # A key number quotes its table row, whose other cells are other numbers: a row is no part. 21.43 finds the
    # number that gives it, not Table 3's 5.71 beside it.
    numbers = {h['field_path'] for h in index.search(desk.card_only, '21.43')}
    assert '/key_data/1' in numbers and '/key_data/6' not in numbers


def test_a_number_asked_with_its_percent_sign_finds_the_number(desk):
    # The tables write 5.71 under a header with (%); the card writes the value and its unit apart.
    call = unpack(desk.agent('read', projects=['*']))
    for query in ('5.71%', '５．７１％', 'top-5 error 5.71%'):
        found = call('memo.paper_search', project='default', query=query, excerpts_per_paper=5)
        paper, = found['papers']
        assert found['gaps'] == [] and {'card', 'cleaned', 'original'} <= set(paper['hit_layers'])
        assert [e for e in paper['excerpts'] if e['layer'] == 'card' and '5.71' in e['text'] and e.get('entry_id')]
    index = CardEntryIndex(desk.ws)
    index.build('default')
    entries = {h['entry_id'] for h in index.search('default', '5.71%')}
    assert TASK['entry']['entry_id'] in entries and entries == {h['entry_id'] for h in index.search('default', '5.71')}


def test_a_hit_in_an_older_card_is_an_entry_of_that_card_s_version(desk):
    # 'default' holds card b.md (version 2); it takes a.md (version 1) too, and a card that is no version of the paper.
    desk.add('default', 'card', 'cards/a.md')
    add_card(desk, 'default', a_card_with(desk, lambda fields: fields['comparison_context'][0]['groups'].append('plain-77')))
    call = unpack(desk.agent('read', projects=['*']))
    # plain-56 is only in version 1's first comparison; zero-padding in a comparison of each version.
    for word, wanted in (('plain-56', {(V1, '/comparison_context/0')}), ('zero-padding', None), ('plain-77', set())):
        paper, = call('memo.paper_search', project='default', query=word, excerpts_per_paper=5)['papers']
        named = [e for e in paper['excerpts'] if 'entry_id' in e]
        assert paper['card']['card_version_id'] == V2
        assert named if wanted is None else wanted <= {(e['card_version_id'], e['field_path']) for e in named}
        for shown in named:  # each names the entry of its own version, and the entry holds the word
            assert shown['entry_id'] == entry_ids(1 if shown['card_version_id'] == V1 else 2)[shown['field_path']]
            entry = call('memo.read_card_entry', project='default', paper_id=PAPER_ID,
                         card_version_id=shown['card_version_id'], entry_id=shown['entry_id'])
            assert word in json.dumps(entry['raw_value'])
    # The card that is no version: its hit names no entry.
    assert [e for e in paper['excerpts'] if e['layer'] == 'card'] and named == []
    assert 'comparison_context' in paper['reasons']


def test_what_a_card_does_not_give_is_no_part_in_any_card_language(desk):
    leaves = lambda kind, value: dict(entry_leaves(kind, value))
    # Japanese, the colons and bars half-width or full-width.
    assert leaves('key_data', {'metric': '記載なし', 'value': '記載なし', 'unit': '記載なし',
                               'sample': '標本/対照群: 記載なし | 段階/時点：記載なし', 'stat': '統計量の種類：記載なし'}) == {}
    assert leaves('limitation', {'text': '記載なし', 'quote': '記載なし'}) == {}
    # Chinese with full-width colons and bars, English in capitals, and the two words at once.
    assert leaves('key_data', {'metric': 'top-1 error', 'value': '21.43', 'unit': '%',
                               'sample': '样本/对照组：ResNet-152 ｜ 阶段·时段：未给｜子过程: NOT GIVEN',
                               'stat': '统计类型：单值 | n：未给/not given'}) == {
        '/metric': 'top-1 error', '/value': '21.43', '/unit': '%', '/sample': '样本/对照组：ResNet-152', '/stat': '统计类型：单值'}
    # A quote is a part as written, whatever it holds.
    assert leaves('limitation', {'text': 'n/a', 'quote': '| plain-34 | N/A | 28.54 |'}) == {'/quote': '| plain-34 | N/A | 28.54 |'}

    def nothing_given(fields):
        fields['key_data'][0].update(metric='記載なし', value='記載なし', unit='記載なし', stat='統計量の種類：記載なし',
                                     sample='標本/対照群：記載なし ｜ 段階/時点：記載なし')
        fields['author_limitations_outlook']['limitations'][0]['quote'] = '記載なし'

    project = desk.ws.project_save('Nothing given')['id']
    add_card(desk, project, a_card_with(desk, nothing_given))
    assert card_rows(desk, project, '記載なし') == []
    places = {f['value_locator'] for f in desk.ws.store.list('research_field', project)}
    assert '/key_data/0' not in places and '/key_data/1' in places
    assert not [p for p in places if p.startswith('/author_limitations_outlook/limitations/')]


@pytest.mark.parametrize('name, word', [('cards/legacy/note.md', 'note'), ('cards/legacy/bad_header.md', 'YAML'),
                                        ('cards/legacy/v5.md', 'Dropout'), ('cards/legacy/v6_empty.md', 'Residual')])
def test_text_no_entry_may_be_cited_from_is_searched_as_text(desk, name, word):
    """No card, a header that is not YAML, a card waiting for review and a quarantined card."""
    project = desk.ws.project_save('Other')['id']
    artifact = desk.add(project, 'card', name)
    rows = card_rows(desk, project, word)
    assert rows and not any(r['card_field'] for r in rows)
    state = desk.ws.store.get('research_field_index', artifact)
    assert (state['status'], state['field_ids']) == ('NO_ENTRIES', [])
    call = unpack(desk.agent('read', projects=['*']))
    paper, = call('memo.paper_search', project=project, query=word)['papers']
    assert paper['reasons'] == ['card'] and not [e for e in paper['excerpts'] if 'entry_id' in e]


def test_the_original_text_and_its_tables_are_still_searched(desk):
    config = dict(desk.ws.weights.settings('default')['config'], embedding_profile_ref=None)
    found = desk.ws.index.search('33.33', 'default', limit=8, policy_config=config, record=False, local=True)['results']
    assert [r['material_layer'] for r in found if '33.33' in r['text']] == ['original']


def test_a_value_the_review_removed_is_no_entry_and_what_it_left_still_is(desk):
    def kept_removed(fields):  # the value the review removed is still there: that entry is no entry
        fields.update(completion_status='passed_with_omissions',
                      omissions=[{'location': 'key_data[3]', 'item_index': 3, 'removed_value': fields['key_data'][3]}])

    def taken_out(fields):  # as the review leaves a card: the item gone, the ones after it one place up
        removed = fields['key_data'].pop(3)
        fields.update(completion_status='passed_with_omissions',
                      omissions=[{'location': 'key_data[3]', 'item_index': 3, 'removed_value': removed}])

    for change, gone in ((kept_removed, ['/key_data/3']), (taken_out, ['/key_data/6'])):
        project = desk.ws.project_save(change.__name__)['id']
        add_card(desk, project, a_card_with(desk, change))
        card_rows(desk, project, 'error')
        places = {f['value_locator'] for f in desk.ws.store.list('research_field', project)}
        assert {p for p in places if p.startswith('/key_data/')} == {f'/key_data/{n}' for n in range(7)} - set(gone)


def test_a_card_indexed_before_entries_were_is_read_again(desk):
    artifact = desk.materials['default', 'card']
    card_rows(desk, 'default', 'zero-padding')
    state = desk.ws.store.get('research_field_index', artifact)
    assert (state['status'], state['projection_version'], state['entry_fields_format']) == (
        'READY', 1, research_fields.ENTRY_FIELDS_FORMAT)
    # A READY record of the same bytes without the entries' format, as an earlier build left it.
    earlier = {k: v for k, v in state.items() if k not in ('projection_version', 'entry_fields_format')}
    desk.ws.store.put('research_field_index', artifact, 'default', dict(earlier, field_count=0, field_ids=[]))
    assert entry_of(card_rows(desk, 'default', 'zero-padding'), '/comparison_context/0')
    assert desk.ws.store.get('research_field_index', artifact)['field_count'] == len(entry_ids(2))


# -- the card entry index --

def test_adding_library_files_builds_the_entries_and_their_places(desk):
    project = desk.ws.project_save('From the library')['id']
    added = library_add(desk, project, {'CORE_CARD': 'cards/b.md', 'CORE_CLEAN_DOCUMENT': 'paper.md',
                                        'CORE_RAW_DOCUMENT': 'paper.raw.md'})
    assert (added['status'], added['indexed']) == ('PASS', 3)
    index = CardEntryIndex(desk.ws)
    assert index.build_of(project)['versions'] == [[SOURCE, V2]] and index.build_of(project)['unavailable'] == []
    ids = entry_ids(2)
    # Each entry by its parts, the parts the card marks as not given left out.
    found, = index.search(project, 'zero-padding')
    assert (found['source_sha256'], found['card_version_id'], found['entry_id']) == (SOURCE, V2, ids['/comparison_context/0'])
    assert found['matched'] == ['/condition'] and found['parts']['/groups/0'] == 'plain-18'
    assert '/time' not in found['parts']
    # Several parts of one entry hold the words: it is given once.
    hits = [h['entry_id'] for h in index.search(project, 'ResNet-34 B')]
    assert len(hits) > 1 and len(hits) == len(set(hits))
    # The first Agent task's entry: Table 3's cell, read back in the cleaned text.
    task, = [h for h in index.search(project, '5.71') if h['entry_id'] == TASK['entry']['entry_id']]
    assert task['locations'] == [TASK['with_card_and_paper']['located']['status']]
    assert TASK['entry']['card_says'] in task['parts']['/sample']


def test_with_only_the_card_the_entries_have_no_places(desk):
    index = CardEntryIndex(desk.ws)
    assert index.build(desk.card_only)['versions'] == [[SOURCE, V2]]
    rows = tables(desk, desk.card_only)
    assert rows['card_entry_fields'] and rows['card_entry_locations'] == []


def test_cleared_and_built_twice_the_index_is_the_same(desk):
    index = CardEntryIndex(desk.ws)
    library = desk.root / 'profile'
    before = {p: p.read_bytes() for p in library.rglob('*') if p.is_file() and 'card_versions' in p.parts}
    built = [index.build(project) for project in ('default', desk.first)]
    first = [tables(desk, project) for project in ('default', desk.first)]
    for _ in range(2):
        index.clear()
        assert tables(desk, 'default') == {name: [] for name in card_entry_index.NAMES}
        assert [index.build(project) for project in ('default', desk.first)] == built
        assert [tables(desk, project) for project in ('default', desk.first)] == first
    # No entry, version or lineage of the library is written.
    assert {p: p.read_bytes() for p in library.rglob('*') if p.is_file() and 'card_versions' in p.parts} == before
    assert {row[2] for row in first[1]['card_entry_fields']} == {V1}


def test_a_new_format_builds_the_same_files_again(desk, monkeypatch):
    index = CardEntryIndex(desk.ws)
    old = index.build('default')
    with desk.ws.store.tx() as db:
        db.execute("UPDATE card_entry_fields SET text='stale' WHERE project_id='default'")
    assert index.build('default') == old and {r[-1] for r in tables(desk, 'default')['card_entry_fields']} == {'stale'}
    monkeypatch.setattr(card_entry_index, 'INDEX_FORMAT', card_entry_index.INDEX_FORMAT + 1)
    assert index.build('default')['generation'] != old['generation']
    assert 'stale' not in {r[-1] for r in tables(desk, 'default')['card_entry_fields']}


def test_a_damaged_version_is_named_and_the_others_are_built(desk):
    project = desk.ws.project_save('Both versions')['id']
    for layer, name in {'card': 'cards/a.md', **TEXT}.items():
        desk.add(project, layer, name)
    desk.add(project, 'card', 'cards/b.md')
    index = CardEntryIndex(desk.ws)
    assert index.build(project)['versions'] == [[SOURCE, V1], [SOURCE, V2]]
    whole = tables(desk, project)
    record = desk.versions / SOURCE.lower() / 'v' / f'{V1}.json'
    record.write_bytes(record.read_bytes()[:40])
    built = index.build(project)
    assert built['versions'] == [[SOURCE, V2]]
    assert built['unavailable'] == [{'source_sha256': SOURCE, 'card_version_id': V1, 'code': 'VERSION_RECORD_UNREADABLE'}]
    now = tables(desk, project)
    for name in ('card_entry_fields', 'card_entry_locations'):
        assert now[name] == [row for row in whole[name] if row[2] == V2] and now[name]


def test_a_place_that_could_not_be_read_is_looked_up_again(desk, monkeypatch):
    index = CardEntryIndex(desk.ws)
    whole = (index.build(desk.first), tables(desk, desk.first))
    paths = [Path(desk.ws.store.get('artifact', desk.materials[desk.first, layer])['path']) for layer in TEXT]
    kept = {path: path.read_bytes() for path in paths}
    for path in paths:  # the drive with the paper's text is not connected
        path.write_bytes(b'')
    index.clear()
    index.build(desk.first)
    assert {row[9] for row in tables(desk, desk.first)['card_entry_locations']} == {'source_unavailable'}
    for path, data in kept.items():  # connected again: the same files give the same places
        path.write_bytes(data)
    assert (index.build(desk.first), tables(desk, desk.first)) == whole
    # A material that has a page layout now is built again; with nothing changed, nothing is.
    made = []
    monkeypatch.setattr(CardEntryIndex, '_rows', lambda self, project, held: made.append(project) or ([], []))
    assert index.build(desk.first) == whole[0] and made == []
    material = desk.ws.store.get('artifact', desk.materials[desk.first, 'cleaned'])
    desk.ws.store.put('artifact', material['id'], desk.first, dict(material, structure_binding={'structure_id': 'later'}))
    assert index.build(desk.first)['generation'] != whole[0]['generation'] and made == [desk.first]


def test_an_index_that_cannot_be_built_is_logged_and_the_files_stay_added(desk, monkeypatch):
    logged = []
    monkeypatch.setattr('memorive.platform.logs.log_error', lambda module, event, **given: logged.append(given['context']))

    def broken(self, project):  # as a version record without the keys of an entry
        raise KeyError('entries')

    monkeypatch.setattr(CardEntryIndex, 'build', broken)
    project = desk.ws.project_save('From the library')['id']
    added = library_add(desk, project, {'CORE_CARD': 'cards/b.md', 'CORE_CLEAN_DOCUMENT': 'paper.md'})
    assert (added['status'], added['indexed']) == ('PASS', 2) and CardEntryIndex(desk.ws).build_of(project) is None
    assert logged == [{'step': 'library_add', 'project_id': project, 'error': 'KeyError'}]
    assert run(desk.root / 'profile')['card_entries'] == {'unavailable': {}}
    assert {(c['step'], c['error']) for c in logged[1:]} == {('rebuild', 'KeyError')} and len(logged) > 2


def test_a_rebuild_builds_the_index_of_every_project_again(desk):
    index = CardEntryIndex(desk.ws)
    projects = ('default', desk.card_only, desk.first)
    built = {project: (index.build(project), tables(desk, project)) for project in projects}
    with desk.ws.store.tx() as db:
        db.execute('DELETE FROM card_entry_fields')
    result = run(desk.root / 'profile')
    assert result['card_entries'] == {'unavailable': {}}
    assert {project: (index.build_of(project), tables(desk, project)) for project in projects} == built
