"""What is left of research opportunities across processed papers: the fact sheets (paper reading and research
fields use them) and the ledger of opportunities found before 3.00, which the weekly report lists as tensions.
Finding opportunities was taken out in 3.00.

Three made-up papers: two report calibration error after temperature scaling on different data
(0.05 on synthetic reports, 0.11 on real clinical notes), the third states that reports with tables
were not tested.
"""
from __future__ import annotations

import copy
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
import yaml

from memorive.research.common import sealed, write
from memorive.research.opportunities import facts, runs


def card(title, *, question, objects, methods, context, data, results, conclusion, limits=(), outlook=(), status='active'):
    value = {'title': title, 'review_status': status, 'research_question': question, 'research_object': list(objects),
             'method': list(methods), 'comparison_context': [context], 'key_data': list(data),
             'key_results': results, 'author_conclusion': conclusion, 'boundary_conditions': [],
             'author_limitations_outlook': {'limitations': [{'quote': q, 'chunk_id': 'c3'} for q in limits],
                                            'outlook': list(outlook)},
             'source_anchor': {'by_field': {'research_question': [{'chunk_id': 'c1', 'quote': question}]}}}
    return '---\n' + yaml.safe_dump(value, allow_unicode=True) + '---\n\n# ' + title + '\n'


PAPERS = {
    'job-a': card('Calibrating report classifiers on synthetic data', question='Does temperature scaling calibrate report classifiers?',
                  objects=['synthetic radiology reports'], methods=['temperature scaling'],
                  context={'object': 'synthetic reports', 'scale': '1,200 reports'},
                  data=[{'metric': 'expected calibration error', 'value': '0.05', 'unit': 'unitless', 'sample': '1,200 reports',
                         'chunk_id': 'c2', 'quote': 'ECE fell to 0.05 after temperature scaling'}],
                  results='Temperature scaling lowered the calibration error.', conclusion='Temperature scaling is sufficient.'),
    'job-b': card('Calibration of clinical note classifiers', question='How well does temperature scaling calibrate clinical notes?',
                  objects=['real clinical notes'], methods=['temperature scaling'],
                  context={'object': 'real clinical notes', 'scale': '900 notes'},
                  data=[{'metric': 'expected calibration error', 'value': '0.11', 'unit': 'unitless',
                         'sample': '900 notes | phase/time: 未给 | comparator: Not given', 'chunk_id': 'c2', 'quote': 'ECE remained 0.11'},
                        {'metric': 'false recall', 'value': '39%→33%', 'unit': '%', 'chunk_id': 'c2'}],
                  results='Calibration error stayed high.', conclusion='Temperature scaling is not enough for real notes.'),
    'job-c': card('Reading long reports', question='Does evidence drift over long reports?', objects=['long reports'],
                  methods=['attention probing'], context={'object': 'long reports'}, data=[],
                  results='Evidence drifts after 4,000 tokens.', conclusion='Long reports need anchoring.',
                  limits=['We did not test reports that contain tables.']),
}


def days_ago(days):
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()


def library(tmp_path, papers=PAPERS, status=None):
    """The library's products of the papers: a card and chunks each, processed a day ago; add() adds a
    paper later (a job that finished), with status its card's review status."""
    records, files = {}, {}

    def add(job, text, status='active', days=1):
        text = text.replace('review_status: active', 'review_status: ' + status)
        card_path = tmp_path / 'library' / job / 'card.md'
        card_path.parent.mkdir(parents=True, exist_ok=True)
        card_path.write_text(text, encoding='utf-8')
        chunks = card_path.parent / 'chunks.jsonl'
        chunks.write_text('\n'.join(json.dumps({'chunk_id': c, 'text': 'chunk ' + c, 'page_start': n, 'section_path': 'Results'})
                                    for n, c in enumerate(('c1', 'c2', 'c3'), 1)), encoding='utf-8')
        for kind, path in (('CORE_CARD', card_path), ('CORE_CHUNKS', chunks)):
            artifact = f'{job}/{kind}'
            records[artifact] = {'artifact_kind': kind, 'job_id': job, 'content_sha256': f'{job}-{kind}-sha',
                                 'private_path': str(path), 'row': {'display_name': job, 'updated_at': days_ago(days)}}
            files[artifact] = path

    def document(job, name):
        """The source document of a job, listed in the library while the job still runs."""
        records[f'{job}/CORE_DOCUMENT'] = {'artifact_kind': 'CORE_DOCUMENT', 'job_id': job, 'content_sha256': job + '-doc',
                                           'row': {'display_name': name, 'updated_at': days_ago(0)}}

    for job, text in papers.items():
        add(job, text, (status or {}).get(job, 'active'))
    return SimpleNamespace(core_artifacts=lambda: copy.deepcopy(records), resolve_core_private_artifact=files.__getitem__,
                           records=records, add=add, document=document)


def ids(sheets):
    """fact id by (paper title, field) for the tests below: the first fact of each field."""
    found = {}
    for s in sheets:
        for f in s['facts']:
            found.setdefault((s['title'], f['field']), f['id'])
    return found


# Fact sheets

def test_a_fact_sheet_holds_what_the_card_says_with_its_place_in_the_paper(tmp_path):
    lib = library(tmp_path)
    sheets = facts.papers(lib.core_artifacts(), lib.resolve_core_private_artifact)
    assert [s['paper'] for s in sheets] == ['P1', 'P2', 'P3']
    first = sheets[0]
    data = next(f for f in first['facts'] if f['field'] == 'key_data')
    assert data['text'] == 'expected calibration error：0.05（1,200 reports）'
    assert data['quote'] == 'ECE fell to 0.05 after temperature scaling'
    assert (data['page'], data['section']) == (2, 'Results')
    assert next(f for f in first['facts'] if f['field'] == 'comparison_context')['text'] == '对象：synthetic reports；尺度：1,200 reports'
    assert first['library_files'] == [{'id': 'job-a/CORE_CARD', 'content_hash': 'job-a-CORE_CARD-sha'}]
    second = [f['text'] for f in sheets[1]['facts'] if f['field'] == 'key_data']
    assert second == ['expected calibration error：0.11（900 notes）', 'false recall：39%→33%']    # nothing "not given", no second %
    third = sheets[2]
    assert [f['text'] for f in third['facts'] if f['field'] == 'limitation'] == ['We did not test reports that contain tables.']


@pytest.mark.parametrize('state', ['pending', 'quarantined'])
def test_only_an_admitted_card_gives_a_fact_sheet(tmp_path, state):
    lib = library(tmp_path, status={'job-b': state})
    sheets = facts.papers(lib.core_artifacts(), lib.resolve_core_private_artifact)
    assert [s['title'] for s in sheets] == ['Calibrating report classifiers on synthetic data', 'Reading long reports']


# Where a fact is in the paper. A made-up paper: page 5 has an ImageNet table (21.43), page 8 a COCO
# table with two columns (48.4 and 27.2). The card's results paragraph is about COCO but anchors both tables.

TABLES = {'c5': {'text': 'Table 3. ResNet-152 10-crop top-1 error 21.43', 'page': 5, 'section': 'ImageNet'},
          'c8': {'text': 'Table 8. ResNet-101 COCO mAP@.5 48.4 mAP@[.5, .95] 27.2', 'page': 8, 'section': 'COCO'}}
IMAGENET = {'chunk_id': 'c5', 'quote': 'ResNet-152 10-crop top-1 error 21.43'}
COCO = {'chunk_id': 'c8', 'quote': 'ResNet-101 COCO mAP@.5 48.4 mAP@[.5, .95] 27.2'}


def coco_card(anchors=(IMAGENET, COCO)):
    return {'title': 'Residual networks', 'key_results': 'ResNet-101 reaches 27.2% mAP@[.5, .95] on COCO.',
            'key_data': [{'metric': 'COCO mAP@[.5, .95]', 'value': '27.2', 'unit': '%', **COCO}],
            'source_anchor': {'by_field': {'key_results': list(anchors)}}}


def fact_of(card, field):
    return next(f for f in facts.sheet(1, card, TABLES) if f['field'] == field)


@pytest.mark.parametrize('anchors', [(IMAGENET, COCO), (COCO, IMAGENET)], ids=['imagenet-first', 'coco-first'])
def test_a_result_anchored_in_two_tables_takes_the_place_of_neither(anchors):
    results = fact_of(coco_card(anchors), 'key_results')
    assert (results['chunk_id'], results['page'], results['section'], results['quote']) == (None, None, None, None)
    assert results['location_status'] == 'field_level_only'
    assert {(c['page'], c['quote']) for c in results['candidates']} == {(5, IMAGENET['quote']), (8, COCO['quote'])}
    # The key_data entry names its own chunk: it keeps the COCO table and its row, both columns in view. Nobody
    # has looked it up in the paper, so it has no status: it shows as before.
    row = fact_of(coco_card(anchors), 'key_data')
    assert (row['page'], row['quote']) == (8, COCO['quote'])
    assert 'location_status' not in row and 'candidates' not in row


def test_older_cards_anchors_are_read_by_their_shape():
    # v2 and v3 cards give a field {section_page, chunk_ids}; reading it as a list raised KeyError: 0.
    v2 = {'research_question': 'Does depth help?', 'key_results': 'Deeper is better.', 'author_conclusion': 'Go deeper.',
          'source_anchor': {'by_field': {
              'research_question': {'section_page': 'p. 5', 'chunk_ids': ['c5']},
              'key_results': {'section_page': 'pp. 5-8', 'chunk_ids': ['c5', 'c8']},
              'author_conclusion': {'section_page': 'p. 9', 'chunk_ids': []}}}}    # a page only
    question, results, conclusion = facts.sheet(1, v2, TABLES)
    assert (question['chunk_id'], question['page'], question['quote'], question['location_status']) == ('c5', 5, None, 'field_level_only')
    assert (results['chunk_id'], results['location_status'], [c['page'] for c in results['candidates']]) == (None, 'field_level_only', [5, 8])
    assert (conclusion['chunk_id'], conclusion['page'], conclusion['location_status']) == (None, None, 'field_level_only')
    # A v1 card has one anchor for the whole card: only a card-level source, no field's place.
    v1 = {'key_results': 'Deeper is better.', 'source_anchor': {'chunk_id': 'c5', 'section_page': 'p. 5'}}
    assert [(f['chunk_id'], f['location_status']) for f in facts.sheet(1, v1, TABLES)] == [(None, 'field_level_only')]


def test_a_place_in_chunks_that_cannot_be_read_now_is_marked_so():
    # The paper's chunks file is offline or gone: chunk_texts gives nothing.
    by_field = {f['field']: f for f in facts.sheet(1, coco_card(), {})}
    assert [(by_field[k]['chunk_id'], by_field[k]['location_status']) for k in ('key_data', 'key_results')] == [
        ('c8', 'source_unavailable'), (None, 'source_unavailable')]
    # A chunk named that the readable chunks do not hold is no place either, but the source can be read.
    [conclusion] = facts.sheet(1, {'author_conclusion': 'Go deeper.', 'source_anchor': {'by_field': {
        'author_conclusion': [{'chunk_id': 'c9', 'quote': None}]}}}, TABLES)
    assert (conclusion['chunk_id'], conclusion['page'], conclusion['location_status']) == ('c9', None, 'field_level_only')


def test_a_field_quoted_twice_in_one_chunk_keeps_the_chunk_but_no_quote():
    card = {'author_conclusion': 'Depth helps detection.', 'source_anchor': {'by_field': {'author_conclusion': [
        {'chunk_id': 'c8', 'quote': 'mAP@.5 48.4'}, {'chunk_id': 'c8', 'quote': 'mAP@[.5, .95] 27.2'}]}}}
    conclusion = fact_of(card, 'author_conclusion')
    assert (conclusion['chunk_id'], conclusion['page'], conclusion['quote']) == ('c8', 8, None)
    assert [c['quote'] for c in conclusion['candidates']] == ['mAP@.5 48.4', 'mAP@[.5, .95] 27.2']


def test_the_boundary_conditions_place_is_a_conditions_own_only_when_there_is_one_condition():
    def conditions(*items):
        return facts.sheet(1, {'boundary_conditions': list(items), 'source_anchor': {'by_field': {
            'boundary_conditions': [{'chunk_id': 'c5', 'quote': '10-crop'}]}}}, TABLES)
    [only] = conditions('10-crop testing')
    assert (only['page'], only['quote'], only['location_status']) == (5, '10-crop', 'field_level_only')
    both = conditions('10-crop testing', 'ImageNet validation set')
    assert [(f['page'], f['quote'], f['location_status'], len(f['candidates'])) for f in both] == [(None, None, 'field_level_only', 1)] * 2


# The ledger and the weekly report

def test_the_weekly_report_lists_a_divergence_under_tensions_between_sources(tmp_path):
    papers = [{'title': 'Calibrating report classifiers on synthetic data'}, {'title': 'Calibration of clinical note classifiers'}]
    item = {'kind': 'divergence', 'title': 'Two papers disagree on how far temperature scaling lowers calibration error',
            'fingerprint': 'f' * 64, 'papers': papers, 'status': 'new', 'first_run_id': 'research-run',
            'first_found_at': '2026-08-12T03:00:00Z'}
    gap = dict(item, kind='gap', fingerprint='g' * 64, title='Reports with tables were not tested')
    dismissed = dict(item, fingerprint='d' * 64, status='dismissed', title='Dismissed by the user')
    write(runs.ledger_path(tmp_path), sealed({'revision': 3, 'items': {i['fingerprint']: i for i in (item, gap, dismissed)}}))
    rows = runs.report_rows(tmp_path)
    assert [row['opportunity_kind'] for row in rows] == ['divergence']
    from memorive.research.reports.periodic import render
    params = {'report_window': {'period': 'weekly', 'start': '2026-08-10T00:00:00+08:00', 'end': '2026-08-17T00:00:00+08:00'},
              'material_progress': rows, 'report_cutoff': '2026-08-17T00:30:00+08:00', 'language_context': None}
    with patch('memorive.research.reports.periodic.write', lambda path, value: None):
        result = render(SimpleNamespace(run_path=lambda run_id: Path('.'), update_state=lambda *a, **k: None), 'run-1', params)
    tension = next(s for s in result['digest']['sections'] if s['title'] == '明确来源的潜在张力')
    assert [i['text'] for i in tension['items']] == [
        '分歧：Two papers disagree on how far temperature scaling lowers calibration error'
        '（《Calibrating report classifiers on synthetic data》、《Calibration of clinical note classifiers》）']
    assert 'Two papers disagree' in result['markdown']


def test_without_a_ledger_there_is_nothing_to_list(tmp_path):
    assert runs.read_ledger(tmp_path) == {'revision': 0, 'items': {}} and runs.report_rows(tmp_path) == []
