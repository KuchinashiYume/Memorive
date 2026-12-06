"""A card's entries (documents/card_distillation/entries.py) and the card versions that keep them
(documents/library/card_versions.py), on the sample paper and cards of tests/samples/card_entries. What each test
expects is in that folder's expected.json, written by hand from the cards and the paper.
"""
from __future__ import annotations

import hashlib
import json
import uuid

import pytest

from memorive.documents.card_distillation.entries import ENTRY_PROJECTION_VERSION, card_entries
from memorive.documents.card_distillation.reading import card_view, places
from memorive.documents.library.card_versions import (
    ENTRY_NAMESPACE, CardVersionDamaged, CardVersions, card_version_id, new_entry_id)
from tests.card_entries_samples import EXPECTED, SAMPLES, SOURCE_SHA256 as SOURCE, card_versions, chunk_rows

CARDS = EXPECTED['cards']
CHUNKS = {row['chunk_id']: row for row in chunk_rows()}
PAPER = EXPECTED['paper']['paper_id']


def entries_of(name):
    return card_entries((SAMPLES / name).read_bytes())


def by_path(projected):
    return {entry['field_path']: entry for entry in projected['entries']}


def chunk(short):
    return f'{PAPER}#{short}'


def test_markdown_and_json_give_the_same_entries():
    markdown, as_json = entries_of('cards/a.md'), entries_of(CARDS['cards/a.md']['same_entries_as'])
    assert markdown == as_json
    assert markdown['projection_version'] == ENTRY_PROJECTION_VERSION


@pytest.mark.parametrize('name', [n for n, e in CARDS.items() if 'entries' in e])
def test_entries_in_the_cards_order_with_their_anchors(name):
    projected = entries_of(name)
    assert [[e['field_path'], e['kind'], [a['anchor_id'] for a in e['anchors']]] for e in projected['entries']] \
        == CARDS[name]['entries']


@pytest.mark.parametrize('name', [n for n, e in CARDS.items() if 'kinds' in e])
def test_entries_of_each_kind(name):
    counts = {}
    for entry in entries_of(name)['entries']:
        counts[entry['kind']] = counts.get(entry['kind'], 0) + 1
    assert counts == CARDS[name]['kinds']


@pytest.mark.parametrize('name', [n for n, e in CARDS.items() if 'card_schema_version' in e])
def test_the_cards_own_state(name):
    expected, projected = CARDS[name], entries_of(name)
    assert projected['card_schema_version'] == expected['card_schema_version']
    for key, value in expected.get('card', {}).items():
        found = projected['card'][key]
        assert (len(found) if key == 'omissions' else found) == value
    if 'card_language' in expected:
        assert projected['card_language'] == expected['card_language']
    if 'title' in expected:
        assert projected['title'] == expected['title']


@pytest.mark.parametrize('name', ['cards/a.md', 'cards/b.md'])
def test_each_comparison_is_one_entry_with_its_own_groups(name):
    comparisons = {e['field_path']: e for e in entries_of(name)['entries'] if e['kind'] == 'comparison'}
    assert set(comparisons) == set(CARDS[name]['comparisons'])
    for path, expected in CARDS[name]['comparisons'].items():
        entry = comparisons[path]
        assert entry['anchors'] == []
        assert entry['raw_value']['groups'] == expected['groups']
        if 'condition' in expected:
            assert entry['raw_value']['condition'] == expected['condition']
        for word in expected['own_words']:
            assert word in json.dumps(entry['raw_value'])
            assert not [p for p, other in comparisons.items() if p != path and word in json.dumps(other['raw_value'])]


@pytest.mark.parametrize('name', [n for n, e in CARDS.items() if 'key_data' in e])
def test_key_numbers_keep_their_lines_and_both_checks(name):
    entries = by_path(entries_of(name))
    for path, expected in CARDS[name]['key_data'].items():
        entry = entries[path]
        for key in ('value', 'unit', 'metric', 'sample', 'stat', 'quote'):
            if key in expected:
                assert entry['raw_value'][key] == expected[key]
        for key in ('needs_review', 'credibility', 'credibility_note', 'danger'):
            if key in expected:
                assert entry['status'][key] == expected[key]
        assert entry['status']['field_credibility'] is None
        if 'chunk' in expected:
            assert [(a['scope'], a['chunk_id']) for a in entry['anchors']] == [('entry', chunk(expected['chunk']))]
            assert entry['anchors'][0]['quote'] == entry['raw_value']['quote']


@pytest.mark.parametrize('name', [n for n, e in CARDS.items() if 'field_status' in e])
def test_a_fields_check_goes_with_each_of_its_entries(name):
    entries = by_path(entries_of(name))
    for path, expected in CARDS[name]['field_status'].items():
        status = entries[path]['status']
        for key, value in expected.items():
            assert status[key] == value
        assert status['field_credibility']['credibility'] == status['credibility']


def test_two_quotes_from_one_passage_stay_two_anchors():
    case = CARDS['cards/a.md']['same_passage_two_quotes']
    anchors = by_path(entries_of('cards/a.md'))[case['entry']]['anchors']
    assert [a['quote'] for a in anchors if a['chunk_id'] == chunk(case['chunk'])] == case['quotes']
    # The card view shows that passage once; the entry keeps what the view folds.
    view = card_view((SAMPLES / 'cards/a.md').read_bytes(), places(list(CHUNKS.values())))
    assert len([s for s in view['findings']['sources'] if s['chunk_id'] == chunk(case['chunk'])]) == 1


def test_anchors_keep_the_cards_order_and_every_place():
    entries = by_path(entries_of('cards/a.md'))
    case = CARDS['cards/a.md']['first_anchor_elsewhere']
    anchors = entries[case['entry']]['anchors']
    assert anchors[0]['chunk_id'] == chunk(case['first_chunk'])
    assert CHUNKS[anchors[0]['chunk_id']]['page_start'] == case['first_page']
    assert CHUNKS[chunk(case['coco_chunk'])]['page_start'] == case['coco_page']
    assert chunk(case['coco_chunk']) in [a['chunk_id'] for a in anchors]
    case = CARDS['cards/a.md']['three_places_for_one_condition']
    assert [a['chunk_id'] for a in entries[case['entry']]['anchors']][:3] == [chunk(c) for c in case['chunks']]
    assert {a['scope'] for a in entries[case['entry']]['anchors']} == {'field'}


def test_every_quote_is_in_its_passage():
    for name in ('cards/a.md', 'cards/b.md'):
        for entry in entries_of(name)['entries']:
            for anchor in entry['anchors']:
                if anchor['quote'] and anchor['chunk_id']:
                    assert anchor['quote'] in CHUNKS[anchor['chunk_id']]['text'], (name, anchor['anchor_id'])


def test_a_number_the_second_card_left_out_is_still_in_the_paper():
    values = {e['raw_value']['value'] for e in entries_of('cards/b.md')['entries'] if e['kind'] == 'key_data'}
    for absent in CARDS['cards/b.md']['values_absent']:
        assert absent not in values
    place, = EXPECTED['places']['19.38']
    passage = CHUNKS[chunk(place['chunk'])]
    assert passage['page_start'] == place['page'] and f"| {place['row']} | 19.38 |" in passage['text']
    caption = list(CHUNKS.values())[list(CHUNKS).index(chunk(place['chunk'])) - 1]
    assert caption['text'].startswith(place['table'] + '.')


def test_older_cards_read_by_their_shape():
    v1 = entries_of('cards/legacy/v1.md')
    expected = CARDS['cards/legacy/v1.md']
    assert {a['scope'] for e in v1['entries'] for a in e['anchors']} == {expected['anchor_scope']}
    assert {a['chunk_id'] for e in v1['entries'] for a in e['anchors']} == {chunk(expected['anchor_chunk'])}
    assert by_path(v1)['/research_object']['raw_value'] == 'ImageNet 2012 classification'
    for name in ('cards/legacy/v1.md', 'cards/legacy/v3.md'):
        assert {e['status']['credibility'] for e in entries_of(name)['entries']} \
            == {CARDS[name]['credibility_everywhere']}
    v3 = by_path(entries_of('cards/legacy/v3.md'))
    method = v3['/method/0']['anchors'][0]
    assert {k: method[k] for k in ('chunk_id', 'quote', 'section_page')} \
        == CARDS['cards/legacy/v3.md']['method_anchor']
    assert {a['quote'] for e in v3.values() if e['kind'] != 'key_data' for a in e['anchors']} == {None}
    assert v3['/key_data/0']['status']['needs_review'] is CARDS['cards/legacy/v3.md']['key_data_needs_review']
    v4 = by_path(entries_of('cards/legacy/v4.md'))
    single = CARDS['cards/legacy/v4.md']['single_comparison']
    assert v4[single['field_path']]['raw_value']['groups'] == single['groups']
    v6 = by_path(entries_of('cards/legacy/v6_empty.md'))
    assert not set(CARDS['cards/legacy/v6_empty.md']['no_entry_at']) & set(v6)


@pytest.mark.parametrize('name', [n for n, e in CARDS.items() if e.get('is_card') is False])
def test_text_that_is_no_card_has_no_entries(name):
    assert entries_of(name) is None


def test_entries_of_one_field_do_not_share_their_anchors():
    projected = entries_of('cards/a.md')
    entries = by_path(projected)
    entries['/research_object/0']['anchors'][0]['quote'] = 'changed'
    entries['/research_object/0']['status']['credibility'] = 'changed'
    assert entries['/research_object/1']['anchors'][0]['quote'] is None
    assert entries['/research_object/1']['status']['credibility'] == 'verified'


# -- card versions --

def test_card_version_id_is_the_hash_of_the_card_reference():
    ref = {'source_sha256': 'AB' * 32, 'job_id': 'job-1', 'artifact_id': 'core-card', 'sha256': 'CD' * 32}
    canonical = ('{"artifact_id":"core-card","job_id":"job-1","sha256":"' + 'cd' * 32 + '","source_sha256":"'
                 + 'ab' * 32 + '"}')
    assert card_version_id(ref) == hashlib.sha256(canonical.encode()).hexdigest()
    assert card_version_id({k: v.lower() for k, v in ref.items()}) == card_version_id(ref)
    assert card_version_id(dict(ref, job_id='job-2')) != card_version_id(ref)


def test_entry_ids_come_from_the_version_and_place_they_first_appear_at():
    assert ENTRY_NAMESPACE == uuid.uuid5(uuid.NAMESPACE_URL, 'https://memorive.local/ns/card-entry/v1')
    version = 'ef' * 32
    assert new_entry_id(version, '/key_data/3') == str(uuid.uuid5(ENTRY_NAMESPACE, f'["{version}","/key_data/3"]'))
    assert new_entry_id(version, '/key_data/3') != new_entry_id(version, '/key_data/4')
    assert new_entry_id(version, '/key_data/3') != new_entry_id('0f' * 32, '/key_data/3')


def sample_versions(root):
    shelf = CardVersions(card_versions(root))
    paper = shelf.list_versions(SOURCE)
    records = {}
    for card_name, revision, job in EXPECTED['versions']['revisions']:
        listed = next(v for v in paper['versions'] if v['revision'] == revision)
        assert listed['job_id'] == job
        records[card_name] = shelf.read_version(SOURCE, listed['card_version_id'])
    return shelf, paper, records


def test_the_paper_lists_its_versions_and_the_current_one(tmp_path):
    shelf, paper, records = sample_versions(tmp_path)
    current = records[EXPECTED['versions']['current']]
    assert paper['current']['card_version_id'] == current['card_version_id']
    assert paper['current']['card_ref'] == current['card_ref']
    first, second = (records[name] for name, _r, _j in EXPECTED['versions']['revisions'])
    assert first['parent_card_version_id'] is None
    assert second['parent_card_version_id'] == first['card_version_id']
    assert [v['parent_card_version_id'] for v in paper['versions']] == [None, first['card_version_id']]


@pytest.mark.parametrize('card_name', [name for name, _r, _j in EXPECTED['versions']['revisions']])
def test_a_version_record_agrees_with_its_card(card_name, tmp_path):
    shelf, _paper, records = sample_versions(tmp_path)
    record = records[card_name]
    card = (SAMPLES / card_name).read_bytes()
    assert shelf.card_snapshot(SOURCE, record['card_version_id']) == card
    assert record['card_ref']['sha256'].lower() == hashlib.sha256(card).hexdigest()
    assert record['card_version_id'] == card_version_id(record['card_ref'])
    projected = card_entries(card)
    assert record['card'] == projected['card'] and record['projection_version'] == projected['projection_version']
    assert [{k: v for k, v in e.items() if k not in ('entry_id', 'lineage')} for e in record['entries']] \
        == projected['entries']
    assert len({e['entry_id'] for e in record['entries']}) == len(record['entries'])


def test_the_second_version_keeps_only_the_ids_the_rule_allows(tmp_path):
    _shelf, _paper, records = sample_versions(tmp_path)
    first, second = (records[name] for name, _r, _j in EXPECTED['versions']['revisions'])
    first_ids = {e['field_path']: e['entry_id'] for e in first['entries']}
    assert all(e['entry_id'] == new_entry_id(first['card_version_id'], e['field_path']) for e in first['entries'])
    expected = EXPECTED['versions']
    for entry in second['entries']:
        path, lineage = entry['field_path'], entry['lineage']
        if path in expected['inherited']:
            assert entry['entry_id'] == first_ids[expected['inherited'][path]]
            assert lineage['inherited_from'] == {'card_version_id': first['card_version_id'],
                                                 'entry_id': entry['entry_id']}
            assert lineage['match_basis'] in ('same_quote_range', 'same_table_cell')
        else:
            assert entry['entry_id'] == new_entry_id(second['card_version_id'], path)
            assert lineage['inherited_from'] is None and lineage['match_basis'] is None
            assert bool(lineage['candidates']) is (path not in expected['new_without_candidates'])
        if path in expected['candidate_reasons']:
            assert [(c['entry_id'], c['reason']) for c in lineage['candidates']] \
                == [(first_ids[at], reason) for at, reason in expected['candidate_reasons'][path]]
    assert sorted(n['entry_id'] for n in second['not_extracted']) \
        == sorted(first_ids[p] for p in expected['not_extracted_from_a'])
    assert {n['from_card_version_id'] for n in second['not_extracted']} == {first['card_version_id']}


def test_what_is_not_registered_reads_as_absent(tmp_path):
    shelf, paper, _records = sample_versions(tmp_path)
    listed = paper['versions'][0]['card_version_id']
    assert shelf.list_versions('0' * 64) is None
    assert shelf.read_version('0' * 64, listed) is None
    assert shelf.read_version(SOURCE, '0' * 64) is None
    for odd in ('..', '../' + SOURCE, SOURCE + '/v', '', None):
        assert shelf.list_versions(odd) is None
        assert shelf.read_version(odd, listed) is None
        assert shelf.read_version(SOURCE, odd) is None
    assert shelf.read_version(SOURCE.upper(), listed.upper())['card_version_id'] == listed


@pytest.fixture()
def copied(tmp_path):
    shelf = CardVersions(card_versions(tmp_path))
    folder = tmp_path / SOURCE
    first, second = (v['card_version_id'] for v in shelf.list_versions(SOURCE)['versions'])
    return shelf, folder, first, second


def test_a_version_file_the_list_does_not_name_is_not_read(copied):
    shelf, folder, first, second = copied
    paper = json.loads((folder / 'paper.json').read_text('utf-8'))
    paper['versions'] = paper['versions'][:1]
    (folder / 'paper.json').write_text(json.dumps(paper), 'utf-8')
    assert shelf.read_version(SOURCE, second) is None
    assert shelf.read_version(SOURCE, first)['card_version_id'] == first


def test_a_damaged_version_is_reported_and_the_others_still_read(copied):
    shelf, folder, first, second = copied
    (folder / 'v' / f'{second}.json').write_bytes((folder / 'v' / f'{first}.json').read_bytes())
    with pytest.raises(CardVersionDamaged) as damaged:
        shelf.read_version(SOURCE, second)
    assert (damaged.value.code, damaged.value.card_version_id) == ('VERSION_RECORD_MISMATCH', second)
    assert shelf.read_version(SOURCE, first)['card_version_id'] == first
    (folder / 'v' / f'{first}.json').write_bytes(b'{"cut short')
    with pytest.raises(CardVersionDamaged) as damaged:
        shelf.read_version(SOURCE, first)
    assert damaged.value.code == 'VERSION_RECORD_UNREADABLE'


def test_a_changed_or_missing_card_snapshot_is_reported(copied):
    shelf, folder, first, second = copied
    snapshot = folder / 'v' / f'{first}.card.md'
    snapshot.write_bytes(snapshot.read_bytes().replace(b'21.43', b'21.44'))
    with pytest.raises(CardVersionDamaged) as damaged:
        shelf.card_snapshot(SOURCE, first)
    assert damaged.value.code == 'CARD_SNAPSHOT_MISMATCH'
    (folder / 'v' / f'{second}.card.md').unlink()
    with pytest.raises(CardVersionDamaged) as damaged:
        shelf.card_snapshot(SOURCE, second)
    assert damaged.value.code == 'CARD_SNAPSHOT_MISSING'


def test_an_unreadable_list_is_reported(copied):
    shelf, folder, first, _second = copied
    (folder / 'paper.json').write_text('[]', 'utf-8')
    with pytest.raises(CardVersionDamaged) as damaged:
        shelf.list_versions(SOURCE)
    assert damaged.value.code == 'PAPER_LIST_UNREADABLE'
    with pytest.raises(CardVersionDamaged):
        shelf.read_version(SOURCE, first)
