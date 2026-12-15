"""One sentence checked against the paper's text a project holds (research/workspace/sentence_check.py): by an Agent
(memo.check_sentence) and by a reader who selects a sentence of an answer in a connected app (connector.check_sentence).
The cases are the regression cases of the 3.00 plan: ResNet-152's 10-crop top-1 error read in the sample paper's
Table 3 and Table 4 (right, the other table, the other row, not in the paper, worked out from two rows), ResNet-101's
COCO mAP under the other column of Table 8, 5.71 twice in one column, and a VERICITE-like paper whose support rates
of plain retrieval are said of the run with gold PMIDs. Each expectation is what the original table says, written by
hand. Also: a value the cleaned text dropped, read in the original conversion; a project with only the card; a plain
text without pages; and the knowledge entries that cite what was read. No model is asked but the companion's stand-in.
"""
from __future__ import annotations

import hashlib

import pytest

from memorive.documents.library.product_controller import paper_row_id
from memorive.models.gateway.research_prompt_cache import decode_research_prompt
from memorive.research.workspace.service import ResearchWorkspace
from tests.test_card_entry_access import PAPER_ID, Desk
from tests.test_private_notes import Desk as Zotero

RESNET_152 = 'ResNet-152 的 10-crop top-1 错误率为 {}%。'
VERICITE = """# Citation support in medical answers (synthetic sample)

<!-- memorive:page:4 -->

Table 1. Sentence-citation support rate (%) with standard retrieval on BioASQ (421 questions).

| model | k=3 | k=5 |
|---|---|---|
| Mistral-7B | 29.6 | 27.4 |
| Llama-3.1-8B | 33.0 | 31.2 |
| Llama-3.1-70B | 41.2 | 39.8 |

Table 2. Sentence-citation support rate (%) when the gold PMIDs are given (BioASQ, 500 questions).

| model | support |
|---|---|
| Mistral-7B | 22.5 |
| Llama-3.1-70B | 38.1 |
"""


@pytest.fixture
def desk(tmp_path):
    made = Desk(tmp_path)
    yield made
    made.ws.close()


def excerpts(desk, layer, page, project='default'):
    """The ids of the excerpts of a page of the sample paper's text in a layer."""
    with desk.ws.store.read() as db:
        return [r['id'] for r in db.execute('SELECT id FROM chunks WHERE artifact_id=? AND page=? ORDER BY line_start',
                                            (desk.materials[project, layer], page))]


def check(desk, sentence, project='default', **given):
    return desk.ws.developer.call(desk.client('read'), 'memo.check_sentence', {'project': project, 'sentence': sentence, **given})


def one(found):
    (value,) = found['values']
    return value


def said(place):
    return {r['role']: place['text'][r['start']:r['end']] for r in place['ranges']}


# -- ResNet-152 in Table 3 and Table 4 (the 3.00 plan's 7.2) --

def test_the_value_of_table_3_matches_its_row_column_and_caption(desk):
    page_6 = excerpts(desk, 'cleaned', 6)
    value = one(check(desk, RESNET_152.format('21.43'), evidence_ids=page_6))
    assert (value['value'], value['unit'], value['status']) == ('21.43', '%', 'matches')
    (place,) = value['places']
    assert place['cited'] and place['evidence_id'] in page_6 and place['page'] == 6
    assert (place['table'], place['row'], place['column'], place['mismatch']) == (
        'Table 3. Error rates (%, 10-crop testing) on ImageNet validation.', 'ResNet-152', 'top-1 err.', [])
    assert said(place) == {'value': '21.43', 'row_header': 'ResNet-152', 'column_header': 'top-1 err.',
                           'table_caption': 'Table 3. Error rates (%, 10-crop testing) on ImageNet validation.'}
    # Without a citation the paper is read: the sentence of page 5 says 21.43 too, but no row of it is named.
    (place,) = one(check(desk, RESNET_152.format('21.43'), paper_id=PAPER_ID))['places']
    assert (place['page'], place['row'], place['cited']) == (6, 'ResNet-152', False)


def test_the_value_of_table_4_is_not_given_table_3_s_condition(desk):
    value = one(check(desk, RESNET_152.format('19.38'), evidence_ids=excerpts(desk, 'cleaned', 6)))
    assert value['status'] == 'mismatch'
    (place,) = value['places']
    assert (place['table'], place['row'], place['column'], place['mismatch']) == (
        'Table 4. Error rates (%) of single-model results on the ImageNet validation set.', 'ResNet-152', 'top-1 err.', ['table'])
    # 10-crop is Table 3's: Table 4 is not given it, and Table 3's ResNet-152 top-1 says what that run gave.
    assert place['other_tables'] == [{'table': 'Table 3. Error rates (%, 10-crop testing) on ImageNet validation.', 'terms': ['10-crop']}]
    assert [(c['table'][:8], c['row'], c['column'], c['value'], c['conditions']) for c in value['named_cells']] == [
        ('Table 3.', 'ResNet-152', 'top-1 err.', '21.43', ['10-crop'])]


def test_a_value_of_another_row_is_shown_beside_the_row_the_sentence_names(desk):
    value = one(check(desk, RESNET_152.format('22.85'), evidence_ids=excerpts(desk, 'cleaned', 6)))
    (place,) = value['places']
    assert (value['status'], place['row'], place['mismatch'], place['table'][:8]) == ('mismatch', 'ResNet-50', ['row'], 'Table 3.')
    assert [(c['table'][:8], c['row'], c['value']) for c in value['named_cells']] == [
        ('Table 3.', 'ResNet-152', '21.43'), ('Table 4.', 'ResNet-152', '19.38')]


def test_a_value_the_paper_does_not_have_is_not_found_and_the_named_cells_are_given(desk):
    value = one(check(desk, RESNET_152.format('18.38'), evidence_ids=excerpts(desk, 'cleaned', 6)))
    assert (value['status'], value['places'], value['derived']) == ('not_found', [], [])
    assert [(c['table'][:8], c['value'], c['conditions']) for c in value['named_cells']] == [
        ('Table 3.', '21.43', ['10-crop']), ('Table 4.', '19.38', [])]


def test_a_difference_of_two_rows_is_derived_with_both_cells(desk):
    found = check(desk, 'ResNet-152 的 10-crop top-1 错误率比 ResNet-50 低 1.42 个百分点', paper_id=PAPER_ID)
    value = one(found)
    assert (value['value'], value['status'], value['places']) == ('1.42', 'derived', [])
    (derived,) = value['derived']
    assert (derived['operation'], derived['unit']) == ('difference', '%')
    assert [(c['table'][:8], c['row'], c['column'], c['value']) for c in derived['inputs']] == [
        ('Table 3.', 'ResNet-50', 'top-1 err.', '22.85'), ('Table 3.', 'ResNet-152', 'top-1 err.', '21.43')]
    # Each cell named opens with one read of its excerpt.
    opened = found['open']
    assert {o['arguments']['evidence_id'] for o in opened} == {c['evidence_id'] for c in derived['inputs']}
    assert all(o['method'] == 'memo.read_evidence' for o in opened)
    # A knowledge entry citing the excerpt of those cells comes with the check, though no excerpt was cited.
    assert found['history'] == []
    draft = desk.ws.submit_draft('default', 'Depth', 'ResNet-152 errs less than ResNet-50.', 'ImageNet, 10-crop.', 'One table.',
                                 sorted({c['evidence_id'] for c in derived['inputs']}))
    again = check(desk, 'ResNet-152 的 10-crop top-1 错误率比 ResNet-50 低 1.42 个百分点', paper_id=PAPER_ID)
    assert [e['entry_id'] for e in again['history']] == [draft['id']]


def test_a_difference_uses_the_table_and_conditions_named_in_the_sentence(desk):
    def difference(table, number, other='ResNet-50'):
        claim = f'{table}: {other} and ResNet-152 differ by {number} percentage points in top-1.'
        return one(check(desk, claim, paper_id=PAPER_ID))

    for table, number, other in [('Table 3', '1.42', 'ResNet-50'), ('表 4', '2.46', 'ResNet-34 B')]:
        value = difference(table, number, other)
        assert value['status'] == 'derived'
        assert all(c['table'].startswith('Table ' + table[-1] + '.') for c in value['derived'][0]['inputs'])
    wrong = difference('Table 4', '1.42')
    assert (wrong['status'], wrong['derived']) == ('not_found', [])
    assert {c['value'] for c in wrong['named_cells']} == {'19.38'}
    assert difference('Table 99', '1.42')['named_cells'] == []
    assert difference('10-crop', '2.46', 'ResNet-34 B')['status'] == 'not_found'


def test_a_percentage_and_a_duration_keep_their_own_units(desk, tmp_path):
    paper = tmp_path / 'trial.md'
    paper.write_text('Table 1. Trial time and success (%).\n\n'
                     '| method | time (s) | success (%) |\n|---|---|---|\n| Alpha | 21.43 | 9.25 |\n\n'
                     'Table 2. Scores.\n\n| method | score |\n|---|---|\n| Beta | 17.25 |\n', encoding='utf-8')
    source = hashlib.sha256(paper.read_bytes()).hexdigest()
    desk.ws.index.add_library_file('default', path=paper, root=tmp_path, external_id='cleaned:trial.md', expected_hash=source,
                                   title='Trial', document_id='doc_' + source, source_content_hash=source, material_layer='cleaned')

    def read_value(sentence):
        return one(check(desk, sentence, paper_id=paper_row_id(source.upper())))

    for claim in ('Table 1. Alpha time was 21.43 seconds.', 'Table 1. Alpha success was 9.25%.'):
        assert read_value(claim)['status'] == 'matches'
    for claim in ('Table 1. Alpha time was 21.43%.', 'Table 1. Alpha success was 9.25s.'):
        value = read_value(claim)
        assert value['status'] == 'mismatch'
        assert value['places'][0]['mismatch'] == ['unit']
    unknown = read_value('Table 2. Beta score was 17.25%.')
    assert (unknown['status'], unknown['places'][0]['missing'][-1]) == ('located', 'unit')


# -- the other column of Table 8, and one value twice in a column (7.3, 7.4) --

def test_a_coco_value_under_the_other_column_shows_the_row_s_columns(desk):
    value = one(check(desk, 'ResNet-101 的 COCO mAP@.5 为 27.2%', paper_id=PAPER_ID))
    (place,) = value['places']
    assert (value['status'], place['column'], place['mismatch']) == ('mismatch', 'mAP@[.5, .95]', ['column'])
    assert place['row_cells'] == [{'column': 'mAP@.5', 'value': '48.4'}, {'column': 'mAP@[.5, .95]', 'value': '27.2'}]
    assert [(c['row'], c['column'], c['value']) for c in value['named_cells']] == [('ResNet-101', 'mAP@.5', '48.4')]
    assert one(check(desk, 'ResNet-101 的 COCO mAP@.5 为 48.4%', paper_id=PAPER_ID))['status'] == 'matches'


def test_one_value_twice_in_a_column_is_candidates_until_the_row_is_named(desk):
    value = one(check(desk, 'top-5 错误率为 5.71%', paper_id=PAPER_ID))
    assert value['status'] == 'candidates'
    assert sorted((p['table'][:8], p['row']) for p in value['places']) == [
        ('Table 3.', 'ResNet-152'), ('Table 4.', 'PReLU-net'), ('Table 4.', 'ResNet-34 B')]
    value = one(check(desk, 'ResNet-34 B 的 top-5 错误率为 5.71%', paper_id=PAPER_ID))
    (place,) = value['places']
    assert (value['status'], place['table'][:8], place['row']) == ('matches', 'Table 4.', 'ResNet-34 B')


# -- the support rates of plain retrieval said of gold PMIDs (7.1) --

def test_values_of_plain_retrieval_said_of_gold_pmids_are_read_as_table_1_s(desk, tmp_path):
    paper = tmp_path / 'vericite.md'
    paper.write_text(VERICITE, encoding='utf-8')
    source = hashlib.sha256(paper.read_bytes()).hexdigest()
    desk.ws.index.add_library_file('default', path=paper, root=tmp_path, external_id='cleaned:vericite.md', expected_hash=source,
                                   title='VERICITE', document_id='doc_' + source, source_content_hash=source, material_layer='cleaned')
    found = check(desk, '给定金标准 PMID 时，句子与引用配对的支持率为 27.4%–41.2%。', paper_id=paper_row_id(source.upper()))
    assert [v['value'] for v in found['values']] == ['27.4', '41.2']
    for value, (row, column) in zip(found['values'], [('Mistral-7B', 'k=5'), ('Llama-3.1-70B', 'k=3')]):
        (place,) = value['places']
        assert (value['status'], place['table'][:8], place['row'], place['column'], place['mismatch']) == (
            'mismatch', 'Table 1.', row, column, ['table'])
        assert [(t['table'][:8], t['terms']) for t in place['other_tables']] == [('Table 2.', ['pmid'])]
    # The run with gold PMIDs lists two models: what it says of one of them matches.
    (place,) = one(check(desk, '给定金标准 PMID 时，Mistral-7B 的支持率为 22.5%', paper_id=paper_row_id(source.upper())))['places']
    assert (place['table'][:8], place['row'], place['mismatch'], place['other_tables']) == ('Table 2.', 'Mistral-7B', [], [])


def test_a_value_in_a_cell_past_the_last_heading_is_placed_without_a_column(desk, tmp_path):
    # Row B has one cell more than the table has headings: 3.2 stands in a cell no column names.
    paper = tmp_path / 'gauges.md'
    paper.write_text('# Gauges\n\nTable 1. Pressure rise by gauge (kPa).\n\n| gauge | day 1 |\n|---|---|\n| A | 1.8 |\n'
                     '| B | 2.9 | 3.2 |\n', encoding='utf-8')
    source = hashlib.sha256(paper.read_bytes()).hexdigest()
    desk.ws.index.add_library_file('default', path=paper, root=tmp_path, external_id='cleaned:gauges.md', expected_hash=source,
                                   title='Gauges', document_id='doc_' + source, source_content_hash=source, material_layer='cleaned')
    value = one(check(desk, 'Gauge B read 3.2 kPa', paper_id=paper_row_id(source.upper())))
    (place,) = value['places']
    assert (value['status'], place['table'], place['row'], place['column']) == (
        'located', 'Table 1. Pressure rise by gauge (kPa).', 'B', None)
    assert said(place) == {'value': '3.2', 'row_header': 'B', 'table_caption': 'Table 1. Pressure rise by gauge (kPa).'}
    assert place['row_cells'] == [{'column': 'day 1', 'value': '2.9'}, {'column': None, 'value': '3.2'}]


# -- tables told apart by a number, a letter or a charge --

RIVERS = """# Rivers (synthetic sample)

Table 1. DOC and TN of the river samples at pH 7.

| Sample | DOC (mg/L) | TN (mg/L) |
|---|---|---|
| River A | 2.45 | 0.39 |
| River B | 1.92 | 0.31 |

Table 2. DOC and TN of the river samples at pH 4.

| Sample | DOC (mg/L) | TN (mg/L) |
|---|---|---|
| River A | 3.87 | 0.45 |
| River B | 2.76 | 0.36 |

Table 3. DOC of the lake samples by pH.

| Sample | pH | DOC |
|---|---|---|
| Lake C | 7 | 5.14 |
| Lake D | 4 | 6.28 |

Table 4. Formulas (%) of the samples by ESI(−).

| Sample | CHO | CHON |
|---|---|---|
| SRNOM | 71.3 | 12.8 |

Table 5. Formulas (%) of the samples by ESI(+).

| Sample | CHO | CHON |
|---|---|---|
| SRNOM | 44.7 | 39.1 |

Table 6. COD of the effluent of R-1.

| Parameter | Effluent |
|---|---|
| COD | 306.76 |

Table 7. COD of the effluent of R-2.

| Parameter | Effluent |
|---|---|
| COD | 374.91 |

表 8 第 1 阶段的膜通量

| 反应器 | 通量 |
|---|---|
| AnMBR | 8.25 |

表 9 第 2 阶段的膜通量

| 反应器 | 通量 |
|---|---|
| AnMBR | 9.75 |

Table 10. DOC of the river samples at pH 10.

| Sample | DOC |
|---|---|
| River A | 5.05 |

Table 11. TN of the river samples in 2019.

| Sample | TN |
|---|---|
| River A | 0.52 |
"""


FEED = """# Salt (synthetic sample)

Table 1. COD of the feed at 500 mg/L NaCl.

| Parameter | Feed |
|---|---|
| COD | 120 |

Table 2. COD of the feed at 1000 mg/L NaCl.

| Parameter | Feed |
|---|---|
| COD | 130 |
"""


def reader(desk, tmp_path, text):
    """Checks a sentence against a paper of this text: the values it states."""
    paper = tmp_path / 'paper.md'
    paper.write_text(text, encoding='utf-8')
    source = hashlib.sha256(paper.read_bytes()).hexdigest()
    desk.ws.index.add_library_file('default', path=paper, root=tmp_path, external_id='cleaned:paper.md', expected_hash=source,
                                   title='Paper', document_id='doc_' + source, source_content_hash=source, material_layer='cleaned')
    return lambda sentence: check(desk, sentence, paper_id=paper_row_id(source.upper()))['values']


@pytest.fixture
def rivers(desk, tmp_path):
    return reader(desk, tmp_path, RIVERS)


def test_a_condition_that_differs_in_a_number_is_the_other_table_s(rivers):
    for sentence in ('The DOC of River A was 3.87 mg/L at pH 7.', 'pH 为 7 时，River A 的 DOC 为 3.87 mg/L。'):
        (value,) = rivers(sentence)
        (place,) = value['places']
        assert (value['status'], place['table'][:8], place['mismatch']) == ('mismatch', 'Table 2.', ['table'])
        assert [(t['table'][:8], t['terms']) for t in place['other_tables']] == [('Table 1.', ['pH 7'])]
        # The cell the sentence should have quoted says which condition it stands under.
        right = [(c['value'], 'pH 7' in c['conditions']) for c in value['named_cells'] if c['table'].startswith('Table 1.')]
        assert right == [('2.45', True)]
    (value,) = rivers('By ESI(−), CHO formulas make up 44.7% of SRNOM.')
    assert (value['status'], [t['terms'] for t in value['places'][0]['other_tables']]) == ('mismatch', [['ESI(-)']])
    (value,) = rivers('第 1 阶段 AnMBR 的通量为 9.75。')
    assert (value['status'], [t['terms'] for t in value['places'][0]['other_tables']]) == ('mismatch', [['第 1 阶段']])
    for sentence in ('The DOC of River A was 2.45 mg/L at pH 7.', 'At pH 4, River A had a DOC of 3.87 mg/L.',
                     'By ESI(−), CHO formulas make up 71.3% of SRNOM.'):
        assert [value['status'] for value in rivers(sentence)] == ['matches'], sentence


def test_a_sentence_of_both_conditions_is_given_neither_as_the_other_s(rivers):
    values = rivers('The DOC of River A fell from 3.87 mg/L at pH 4 to 2.45 mg/L at pH 7.')
    assert [(v['value'], v['status'], v['places'][0]['other_tables']) for v in values] == [('3.87', 'matches', []), ('2.45', 'matches', [])]
    values = rivers('The effluent COD was 306.76 mg/L in R-1 and 374.91 mg/L in R-2.')
    assert [(v['value'], v['status']) for v in values] == [('306.76', 'matches'), ('374.91', 'matches')]


def test_a_range_and_the_year_of_a_citation_are_not_the_other_table_s(rivers):
    # Table 10 is of pH 10: Table 1 (pH 7) lies between it and Table 2 (pH 4).
    (value,) = rivers('Between pH 4 and pH 10 River A had a DOC of 2.45 mg/L.')
    assert (value['status'], value['places'][0]['other_tables']) == ('matches', [])
    (value,) = rivers('Between pH 8 and pH 10 River A had a DOC of 2.45 mg/L.')
    assert [t['terms'] for t in value['places'][0]['other_tables']] == [['pH 10']]
    for cited in ('(Li et al., 2019)', 'as in Li et al. (2019)'):
        (value,) = rivers(f'River A had a DOC of 2.45 mg/L {cited}.')
        assert (value['status'], value['places'][0]['other_tables']) == ('matches', []), cited
    (value,) = rivers('In 2019, River A had a DOC of 2.45 mg/L.')
    assert [t['terms'] for t in value['places'][0]['other_tables']] == [['2019']]


def test_a_condition_and_a_value_of_one_unit_are_no_range(desk, tmp_path):
    value = reader(desk, tmp_path, FEED)('At 1000 mg/L NaCl the feed COD was 120 mg/L.')[-1]
    assert (value['value'], [t['terms'] for t in value['places'][0]['other_tables']]) == ('120', [['1000 mg/L']])


def test_a_condition_in_the_row_of_the_value_is_its_own(rivers):
    # Table 1 says pH 7 in its caption; Table 3 gives each sample its pH in a column.
    (value,) = rivers('The DOC of Lake C was 5.14 mg/L at pH 7.')
    assert (value['status'], value['places'][0]['other_tables']) == ('matches', [])
    (value,) = rivers('The DOC of Lake D was 6.28 mg/L at pH 7.')
    assert (value['status'], [t['terms'] for t in value['places'][0]['other_tables']]) == ('mismatch', [['pH 7']])


def test_a_difference_is_not_taken_from_the_table_of_another_number(rivers):
    # 3.87 - 2.76 = 1.11 in Table 2 (pH 4); Table 1 (pH 7) gives 2.45 - 1.92 = 0.53.
    for condition, number, status in (('pH 4', '1.11', 'derived'), ('pH 7', '1.11', 'not_found'), ('pH 7', '0.53', 'derived')):
        (value,) = rivers(f'At {condition}, River A and River B differ by {number} mg/L in DOC.')
        assert value['status'] == status, (condition, number)


# -- what is read --

def test_a_value_the_cleaned_text_dropped_is_read_in_the_original(desk):
    # Table 9 of page 10 is only in the original conversion; the sentence cites page 6 of the cleaned text.
    found = check(desk, 'ResNet-152 每个 epoch 训练 33.33 小时', evidence_ids=excerpts(desk, 'cleaned', 6))
    value = one(found)
    (place,) = value['places']
    assert (value['status'], place['page'], place['cited'], place['row']) == ('matches', 10, False, 'ResNet-152')
    assert place['artifact_id'] == desk.materials['default', 'original']
    assert found['read_scope']['materials'] == [desk.materials['default', 'cleaned'], desk.materials['default', 'original']]
    assert found['read_scope']['cited'] == excerpts(desk, 'cleaned', 6) and found['read_scope']['unavailable'] == []


def test_a_project_with_only_the_card_reads_no_value(desk):
    found = check(desk, RESNET_152.format('21.43'), project=desk.card_only, paper_id=PAPER_ID)
    assert found['gaps'] == ['card_only'] and found['read_scope']['materials'] == []
    assert [(v['status'], v['places']) for v in found['values']] == [('not_read', [])]
    # A sentence without a value names none; one with no excerpt and no paper has nothing to be read in.
    assert check(desk, 'Residual nets are easy to optimize.', paper_id=PAPER_ID)['gaps'] == ['no_value']
    assert check(desk, RESNET_152.format('21.43'), evidence_ids=['ev_gone'])['read_scope']['unavailable'] == ['ev_gone']
    assert check(desk, RESNET_152.format('21.43'), evidence_ids=['ev_gone'])['gaps'] == ['nothing_cited']


# -- a sentence selected in a connected app --

CHAT = {'profile_ref': 'api:chat', 'eligible': True, 'profile_kind': 'API', 'binding_hash': 'c', 'model_name': 'chat'}
RECEIPT = {'model_name': 'm', 'execution_receipt': {'status': 'PASS', 'token_usage': {'input_tokens': 3}}}
TABLES = """# ResNet

Table 3. Error rates (%, 10-crop testing) on ImageNet validation.

| model | top-1 err. | top-5 err. |
|---|---|---|
| ResNet-50 | 22.85 | 6.71 |
| ResNet-152 | 21.43 | 5.71 |

Table 4. Error rates (%) of single-model results on the ImageNet validation set.

| method | top-1 err. | top-5 err. |
|---|---|---|
| ResNet-34 B | 21.84 | 5.71 |
| ResNet-152 | 19.38 | 4.49 |
"""


class Notes:
    """An Obsidian vault of two notes, a plain text without pages and a table without pages; the stand-in answers in two
    sentences, the first citing the pressure note as [1], the second the tables as [2]."""

    def __init__(self, root):
        self.ws = ResearchWorkspace(root / 'workspace', catalog=lambda: [dict(CHAT)], model=self.model)
        vault = root / 'vault'
        vault.mkdir()
        (vault / 'pressure.md').write_text('# Pressure\n\nThe pressure rose by 1.8 kPa in every flask. It fell overnight.\n', encoding='utf-8')
        (vault / 'resnet.md').write_text(TABLES, encoding='utf-8')
        self.connection = self.ws.connections.save('default', 'Notes', 'obsidian', str(vault), writeback=True)
        preview = self.ws.connections.preview(self.connection['id'], paths=['pressure.md', 'resnet.md'])
        self.ws.connections.commit(preview['id'], preview['preview_hash'])

    def model(self, *, profile_ref, prompt, job_id, response_schema):
        if 'words' in response_schema.get('properties', {}):
            return dict(RECEIPT, response={'words': ['pressure', 'resnet', 'error']})
        ids = [i for _, i in sorted({e['title']: e['id'] for e in decode_research_prompt(prompt)['evidence']}.items())]
        said = 'The pressure rose by 1.8 kPa [1]. ResNet-152 has a 10-crop top-1 error of 19.38% [2].'
        return dict(RECEIPT, response={'answer': said, 'citations': ids[:2], 'needs_agent': False})

    def answered(self):
        thread = self.ws.thread_create()
        self.ws.attachments.configure(thread['id'], thread['revision'], {'profile_ref': 'api:chat', 'include_project': True})
        self.ws.ask(thread['id'], 'What do the notes say?', 'request-0001')
        for future in list(self.ws.futures.values()):
            future.result(timeout=60)
        [answer] = [m for m in self.ws.thread_get(thread['id'])['messages'] if m['role'] == 'assistant']
        assert [c['title'] for c in answer['citations']] == ['pressure', 'resnet'], answer
        return thread['id'], answer

    def call(self, method, **params):
        return self.ws.connections.companion('connector.' + method, {'connection_id': self.connection['id'], **params})


@pytest.fixture
def notes(tmp_path):
    made = Notes(tmp_path)
    yield made
    made.ws.close()


def test_a_selected_sentence_is_checked_with_the_excerpt_it_cites(notes):
    thread, answer = notes.answered()
    pressure, tables = (c['id'] for c in answer['citations'])
    found = notes.call('check_sentence', thread_id=thread, message_id=answer['id'], answer_version=1, text='19.38%')
    assert (found['places'], found['cited_by'], found['read_scope']['cited']) == (1, 'sentences', [tables])
    value = one(found)
    (place,) = value['places']
    assert (value['status'], place['row'], place['mismatch'], place['cited']) == ('mismatch', 'ResNet-152', ['table'], True)
    assert [t['terms'] for t in place['other_tables']] == [['10-crop']] and place['missing'] == ['page']
    # A plain text without pages opens the sentence the value stands in, its qualifier with it.
    value = one(notes.call('check_sentence', thread_id=thread, message_id=answer['id'], answer_version=1, text='rose by 1.8'))
    (place,) = value['places']
    assert (value['value'], value['status'], place['evidence_id'], place['missing']) == ('1.8', 'located', pressure, ['page'])
    assert said(place) == {'value': '1.8', 'sentence': 'The pressure rose by 1.8 kPa in every flask.'}


def test_the_knowledge_entries_that_cite_what_was_read_come_with_the_check(notes):
    _thread, answer = notes.answered()
    pressure = answer['citations'][0]['id']
    agent = notes.ws.developer.save({'name': 'Agent', 'enabled': True, 'projects': ['default'], 'connection_ids': [], 'scopes': ['read']})['id']
    ask = lambda: notes.ws.developer.call(agent, 'memo.check_sentence', {
        'project': 'default', 'sentence': 'The pressure rose by 1.8 kPa.', 'evidence_ids': [pressure]})
    first = ask()
    assert first['history'] == [] and one(first)['status'] == 'located'
    draft = notes.call('draft', title='Pressure', claim='It rose by 1.8 kPa.', scope='every flask', limitations='one run',
                       evidence_ids=[pressure])
    (entry,) = ask()['history']
    assert entry['entry_id'] == draft['id']
    shown = notes.ws.developer.call(agent, entry['next']['method'], entry['next']['arguments'])
    assert [e['entry_id'] for e in shown['entries']] == [draft['id']]


def test_an_entry_first_made_of_a_private_note_is_named_by_the_version_that_cites_the_paper(tmp_path):
    desk = Zotero(tmp_path)
    try:
        found = desk.ws.index.search('permeate flux 42 LMH', 'default', limit=8)['results']
        paper = next(r['id'] for r in found if r.get('material') == 'document')
        first = desk.ws.submit_draft('default', 'Flux', 'The flux may be overstated.', 'This paper only.', "One reader's note.",
                                     [desk.excerpt('default')], reason='My own comment says so.')
        first = desk.ws.store.get('feedback', first['id'])
        second = desk.ws.feedback_revise(first['id'], first['revision'], {'claim': 'The permeate flux was 42 LMH at 1 bar.'},
                                         evidence_ids=[paper], reason='The paper says so.')
        client = desk.client()  # no grant: the first version, made of the comment, is hidden from it
        (entry,) = desk.call(client, 'memo.check_sentence', project='default', sentence='The permeate flux was 42 LMH at 1 bar.',
                             evidence_ids=[paper])['history']
        assert entry['entry_id'] == second['id']
        (shown,) = desk.call(client, entry['next']['method'], **entry['next']['arguments'])['entries']
        assert [v['reason'] for v in shown['versions']] == ['The paper says so.']
    finally:
        desk.ws.close()
