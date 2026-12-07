"""Where an entry's anchor stands in the paper's text a project holds (research/workspace/entry_evidence.py, read
through memo.read_entry_evidence): the sample paper's page 6, one excerpt with Table 3 and Table 4, and the entries of
its two card versions that stand on them; a value twice in one table; a condition that stands on a table caption and
a method passage; captions below their tables; a value whose row or column is not found; a value cell out of a
table; code points; a quote across the line ends of its paragraph; a superscript written either way; a paper with a
page layout; a material that cannot be read now; and the job a card material keeps, by which its card version is
found. No model is asked.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from memorive.research.workspace.entry_evidence import EntryEvidence, pages
from tests.card_entries_samples import EXPECTED, SAMPLES, SOURCE_SHA256 as SOURCE
from tests.test_card_entry_access import PAPER_ID, Desk, unpack

VERSIONS = json.loads((SAMPLES / 'card_versions' / 'paper.json').read_text(encoding='utf-8'))['versions']
FIRST, SECOND = (next(v['card_version_id'] for v in VERSIONS if v['revision'] == n) for n in (1, 2))
EXPECTED_B = EXPECTED['cards']['cards/b.md']


@pytest.fixture
def desk(tmp_path):
    made = Desk(tmp_path)
    # A third project holds version 1 (card a.md) and the paper's text.
    made.first = made.ws.project_save('Version 1')['id']
    for layer, name in (('card', 'cards/a.md'), ('cleaned', 'paper.md'), ('original', 'paper.raw.md')):
        made.materials[made.first, layer] = made.add(made.first, layer, name)
    yield made
    made.ws.close()


def read(desk, field_path, anchor=0, *, project='default', version=SECOND):
    """memo.read_entry_evidence of the entry at field_path, for its anchor number `anchor`, as an Agent reads it."""
    call = unpack(desk.agent('read', projects=['*']))
    entries = call('memo.card_entries', project=project, paper_id=PAPER_ID, card_version_id=version, limit=100)['entries']
    entry_id = next(e['entry_id'] for e in entries if e['field_path'] == field_path)
    entry = call('memo.read_card_entry', project=project, paper_id=PAPER_ID, card_version_id=version, entry_id=entry_id)
    return call(**entry['next'][anchor])


def said(place):
    return {r['role']: place['text'][r['start']:r['end']] for r in place['ranges']}


def line_of(text, at):
    return text[text.rfind('\n', 0, at) + 1:].split('\n', 1)[0]


def test_two_tables_in_one_excerpt_are_read_apart(desk):
    places = {path: read(desk, path)['locations'] for path in ('/key_data/6', '/key_data/2', '/key_data/5')}
    assert all(len(found) == 1 and found[0]['status'] == 'table_cell_located' and found[0]['missing'] == []
               for found in places.values())
    (third,), (b,), (prelu,) = places.values()
    assert third['evidence_id'] == b['evidence_id'] == prelu['evidence_id']  # page 6 is one excerpt
    assert said(third) == {'quote': '| ResNet-152 | 21.43 | 5.71 |', 'value_cell': '5.71', 'row_header': 'ResNet-152',
                           'column_header': 'top-5 err.',
                           'table_caption': 'Error rates (%, 10-crop testing) on ImageNet validation.'}
    assert (said(b)['row_header'], said(prelu)['row_header']) == ('ResNet-34 B', 'PReLU-net')
    for place, table in ((third, 'Table 3.'), (b, 'Table 4.'), (prelu, 'Table 4.')):
        caption = next(r for r in place['ranges'] if r['role'] == 'table_caption')
        header = next(r for r in place['ranges'] if r['role'] == 'column_header')
        # Each condition and column header is its own table's, though both tables stand in the excerpt.
        top = place['text'].rfind(table, 0, place['ranges'][0]['start'])
        assert line_of(place['text'], caption['start']).startswith(table)
        assert top <= caption['start'] < header['start'] < place['ranges'][0]['start']
    # One row, two columns: Table 8's ResNet-101 under mAP@.5 and under mAP@[.5, .95].
    columns = [said(read(desk, path)['locations'][0])['column_header'] for path in ('/key_data/3', '/key_data/0')]
    assert columns == ['mAP@.5', 'mAP@[.5, .95]']


def test_a_value_twice_in_one_table_gives_candidates_without_a_row(desk):
    # Version 1's /key_data/3 quotes only "5.71" and names Table 4: two rows of Table 4 have it, Table 3 a third.
    # Its condition is Table 4's caption, found in both; only the row is not known.
    shown = read(desk, '/key_data/3', project=desk.first, version=FIRST)
    assert shown['gaps'] == [] and len(shown['locations']) == 2
    for place in shown['locations']:
        assert place['status'] == 'candidate' and place['missing'] == ['row_name']
        assert said(place) == {'quote': '5.71', 'value_cell': '5.71', 'column_header': 'top-5 err.',
                               'table_caption': 'Error rates (%) of single-model results on the ImageNet validation set.'}
        assert place['text'].rfind('Table 4.', 0, place['ranges'][0]['start']) > place['text'].rfind('Table 3.', 0, place['ranges'][0]['start'])
    rows = {line_of(p['text'], p['ranges'][0]['start']).split('|')[1].strip() for p in shown['locations']}
    assert rows == {'PReLU-net', 'ResNet-34 B'}


def test_a_condition_on_a_table_caption_and_a_method_passage_is_read_at_both(desk):
    # Version 1's first boundary condition: Table 3's body (no quote), its caption and the method passage of page 3.
    caption, method = (read(desk, '/boundary_conditions/0', n, project=desk.first, version=FIRST) for n in (1, 2))
    (at_caption,), (at_method,) = caption['locations'], method['locations']
    assert (at_caption['page'], at_caption['status'], at_caption['missing']) == (6, 'quote_found', [])
    assert said(at_caption)['table_caption'] == 'Table 3. Error rates (%, 10-crop testing) on ImageNet validation.'
    assert (at_method['page'], at_method['status']) == (3, 'quote_found')
    assert said(at_method)['method_qualifier'] == ('All error rates are measured with 10-crop testing on the validation set '
                                                   'unless stated otherwise.')
    assert read(desk, '/boundary_conditions/0', 0, project=desk.first, version=FIRST)['gaps'] == ['no_quote']
    # A number of the text without a condition beside it: found, its condition left to be checked.
    (cifar,) = read(desk, '/key_data/6', project=desk.first, version=FIRST)['locations']
    assert (cifar['status'], cifar['missing']) == ('quote_found_condition_pending', ['condition'])


def test_table_4_s_comparison_opens_its_caption_and_section_3(desk):
    # Version 2 (a v7 card) names the comparison's own places: Table 4's caption and the default of section 3 its
    # condition takes. Version 1 (v6) names none.
    case = EXPECTED_B['table_4_comparison']
    caption, method = (read(desk, case['entry'], n) for n in (0, case['anchor']))
    (at_caption,), (at_method,) = caption['locations'], method['locations']
    assert (at_caption['page'], at_caption['status']) == (6, 'quote_found')
    assert (at_method['page'], at_method['status'], at_method['missing']) == (case['page'], 'quote_found', [])
    assert case['quote'] in said(at_method).values()
    call = unpack(desk.agent('read', projects=['*']))
    entries = call('memo.card_entries', project=desk.first, paper_id=PAPER_ID, card_version_id=FIRST, limit=100)['entries']
    first = next(e for e in entries if e['field_path'] == case['entry'])
    assert call('memo.read_card_entry', project=desk.first, paper_id=PAPER_ID, card_version_id=FIRST,
                entry_id=first['entry_id'])['anchors'] == []


def place_of(ws, quote, material, *, kind='key_data', held=None, project='default'):
    record = {'source_sha256': 'A' * 64, 'card_version_id': 'b' * 64}
    entry = {'entry_id': 'e', 'kind': kind, 'evidence': [dict(held or {}, anchor_id='a')]}
    return EntryEvidence(ws.index).locate(project, record, entry, {'anchor_id': 'a', 'quote': quote},
                                          {'cleaned': [ws.store.get('artifact', material)]})


def library_file(desk, name, text, **given):
    folder = Path(desk.ws.store.root).parent / 'library'
    folder.mkdir(exist_ok=True)
    (folder / name).write_text(text, encoding='utf-8', newline='\n')
    data = (folder / name).read_bytes()
    return desk.ws.index.add_library_file('default', path=folder / name, root=folder, external_id=name,
                                          expected_hash=hashlib.sha256(data).hexdigest(), title=name,
                                          material_layer='cleaned', **given)


def test_ranges_count_code_points_and_a_number_is_not_found_in_a_longer_one(desk):
    text = '甲🧪é|5.71%|乙😀5.71%|15.71%'  # the shared sample, é decomposed, and a longer number
    material = library_file(desk, 'points.md', text + '\n')
    places, read_ = place_of(desk.ws, '5.71%', material['id'])
    assert read_ == [material['id']] and [p['status'] for p in places] == ['candidate', 'candidate']
    second = places[1]['ranges'][0]
    assert (second['start'], second['end']) == (13, 18) and places[1]['text'][13:18] == '5.71%'
    assert len(places[1]['text'][:13].encode('utf-16-le')) // 2 == 15  # what a page counts in UTF-16
    assert all(p['project_id'] == 'default' and p['offset_unit'] == 'unicode_code_point' for p in places)


def test_a_quote_is_found_across_the_line_ends_of_its_paragraph(desk):
    # The cleaned text keeps a PDF's line ends inside a paragraph. The card copies its quote from a passage that has
    # spaces there, and none between two Han characters.
    text = 'We use SGD with a mini-batch\nsize of 256. The learning rate\nstarts from 0.1.\n\n本文在单模型\n上取得最好结果。\n'
    material = library_file(desk, 'lines.md', text)
    (place,), _read = place_of(desk.ws, 'We use SGD with a mini-batch size of 256.', material['id'], kind='method')
    assert said(place) == {'quote': 'We use SGD with a mini-batch\nsize of 256.'} and place['status'] == 'quote_found'
    (place,), _read = place_of(desk.ws, '本文在单模型上取得最好结果。', material['id'], kind='result')
    assert said(place) == {'quote': '本文在单模型\n上取得最好结果。'}
    assert place_of(desk.ws, 'mini-batchsize', material['id'], kind='method') == ([], [material['id']])


def test_a_superscript_is_found_written_either_way(desk):
    # The cleaned text writes a raised number or mark as <sup>. Chunking, which the card copies its quotes from,
    # writes a number as ^ and drops the tags around a mark: 102 is no quote of 10<sup>2</sup>.
    text = ('starting with a learning rate of 10<sup>−2</sup>, then 10<sup>−3</sup>.\n\n'
            'Table 4. Error rates (%) (except <sup>†</sup> reported on the test set).\n\n'
            'The dose was 10<sup>2</sup> units in 102 runs.\n')
    material = library_file(desk, 'raised.md', text)
    for quote, written in (('a learning rate of 10^−2,', 'a learning rate of 10<sup>−2</sup>,'),
                           ('then 10^−3', 'then 10<sup>−3</sup>'),
                           ('(except † reported on the test set)', '(except <sup>†</sup> reported on the test set)'),
                           ('was 10^2 units', 'was 10<sup>2</sup> units'),
                           ('102', '102')):
        (place,), _read = place_of(desk.ws, quote, material['id'], kind='method')
        assert said(place) == {'quote': written} and place['status'] == 'quote_found'


def test_a_table_that_goes_on_in_the_next_excerpt_keeps_its_header_and_caption(desk):
    # An excerpt ends after 1800 characters: the table's later rows stand in the next excerpt, under the header and
    # caption of the one before. Each excerpt gives its own ranges.
    rows = [f'| run-{n} | {n}.5 |' for n in range(1, 200)]
    text = '\n'.join(['Table 9. Accuracy (%) of each run under condition X.', '', '| run | acc. |', '|---|---|', *rows])
    material = library_file(desk, 'long.md', text + '\n')
    quote = '| run-150 | 150.5 |'
    held = {'table': 'Table 9', 'row_name': 'run-150', 'col_name': 'acc.', 'condition': 'condition X',
            'ranges': [{'start': 0, 'end': len(quote), 'role': 'quote'},
                       {'start': quote.index('150.5'), 'end': quote.index('150.5') + 5, 'role': 'value_cell'},
                       {'start': 2, 'end': 9, 'role': 'row_header'}]}
    (row, top), _read = place_of(desk.ws, quote, material['id'], held=held)
    assert row['evidence_id'] != top['evidence_id'] and row['status'] == top['status'] == 'table_cell_located'
    assert said(row) == {'quote': quote, 'value_cell': '150.5', 'row_header': 'run-150'}
    assert said(top) == {'column_header': 'acc.', 'table_caption': 'condition X'} and row['missing'] == top['missing'] == []
    # A quote across the cut is read in both excerpts.
    first, second = top['text'].split('\n')[-1], row['text'].split('\n')[0]
    places, _read = place_of(desk.ws, first + '\n' + second, material['id'], kind='result')
    assert [said(p)['quote'] for p in places] == [first, second] and {p['status'] for p in places} == {'quote_found'}


BELOW = ('| method | top-5 err. |\n|---|---|\n| ResNet-152 | 5.71 |\n'
         'Table 3. Error rates (%, 10-crop testing) on ImageNet validation.\n\n'
         '| method | top-5 err. |\n|---|---|\n| ResNet-152 | 5.71 |\n'
         'Table 4. Error rates (%) of single-model results.\n')
ABOVE = ('Table 3. Error rates (%, 10-crop testing) on ImageNet validation.\n'
         '| method | top-5 err. |\n|---|---|\n| ResNet-152 | 5.71 |\n'
         'Table 4. Error rates (%) of single-model results.\n'
         '| method | top-5 err. |\n|---|---|\n| ResNet-152 | 5.71 |\n')


@pytest.mark.parametrize('text', [BELOW, ABOVE], ids=['captions below', 'captions above without blank lines'])
def test_a_caption_between_two_tables_is_the_one_on_the_page_s_side(desk, text):
    # Both tables have a row ResNet-152 with 5.71. The caption between them is the first table's when the page puts
    # its captions below its tables, the second's when above.
    material = library_file(desk, 'captions.md', text)
    held = {'table': 'Table 3', 'row_name': 'ResNet-152', 'col_name': 'top-5 err.', 'condition': '10-crop testing'}
    (third,), _read = place_of(desk.ws, '5.71', material['id'], held=held)
    caption = next(r for r in third['ranges'] if r['role'] == 'table_caption')
    assert (third['status'], third['missing']) == ('table_cell_located', [])
    assert line_of(third['text'], caption['start']).startswith('Table 3.')
    assert third['ranges'][0]['start'] == third['text'].index('5.71')  # the first table's row
    (fourth,), _read = place_of(desk.ws, '5.71', material['id'], held=dict(held, table='Table 4'))
    assert fourth['ranges'][0]['start'] == fourth['text'].rindex('5.71')
    # Table 3's condition is no condition of Table 4's row.
    assert (fourth['status'], fourth['missing']) == ('quote_found_condition_pending', ['condition'])


def test_a_value_whose_row_or_column_is_not_found_is_a_candidate(desk):
    text = ('Table 5. Error rates (%) under 10-crop testing.\n\n| method | top-1 err. | top-5 err. |\n|---|---|---|\n'
            '| ResNet-50 | 22.85 | 6.71 |\n')
    material = library_file(desk, 'rows.md', text)
    held = {'table': 'Table 5', 'row_name': 'ResNet-50', 'col_name': 'top-5 err.', 'condition': '10-crop testing'}
    (place,), _read = place_of(desk.ws, '6.71', material['id'], held=held)
    assert (place['status'], place['missing']) == ('table_cell_located', [])
    # The card names another row or another column, or quotes the whole row and marks no value cell in it.
    for given, quote, missing in ((dict(held, row_name='ResNet-101'), '6.71', ['row_name']),
                                  (dict(held, col_name='top-1 err.'), '6.71', ['col_name']),
                                  (held, '| ResNet-50 | 22.85 | 6.71 |', ['col_name'])):
        (place,), _read = place_of(desk.ws, quote, material['id'], held=given)
        assert (place['status'], place['missing']) == ('candidate', missing)


def test_a_value_cell_is_only_a_table_s(desk):
    # The version's evidence marks a value cell in its quote. Here the quote stands in a sentence, or the range it
    # marks in a table row takes in the bars: no cell of a table holds it.
    text = 'The deeper net reached 4.49 top-5 error.\n\n| method | top-5 err. |\n|---|---|\n| ResNet-152 | 4.49 |\n'
    material = library_file(desk, 'cells.md', text)
    sentence = {'ranges': [{'start': 0, 'end': 12, 'role': 'quote'}, {'start': 8, 'end': 12, 'role': 'value_cell'}]}
    (place,), _read = place_of(desk.ws, 'reached 4.49', material['id'], held=sentence)
    assert said(place) == {'quote': 'reached 4.49'} and place['status'] == 'quote_found_condition_pending'
    row = '| ResNet-152 | 4.49 |'
    bars = {'row_name': 'ResNet-152', 'ranges': [{'start': 0, 'end': len(row), 'role': 'quote'},
                                                 {'start': 13, 'end': len(row), 'role': 'value_cell'}]}
    (place,), _read = place_of(desk.ws, row, material['id'], held=bars)
    assert (place['status'], place['missing']) == ('candidate', ['col_name', 'condition'])
    # Excerpts without line numbers are read one by one.
    unnumbered = [{'page': 1, 'line_start': None, 'line_end': None, 'text': t} for t in 'ab']
    assert [len(run) for run in pages(unnumbered)] == [1, 1]


def test_a_material_that_cannot_be_read_now_is_no_place(desk):
    material = library_file(desk, 'gone.md', 'All runs used 10-crop testing.\n')
    with open(material['path'], 'a', encoding='utf-8') as copy:  # the workspace's copy changed
        copy.write('changed\n')
    (place,), read_ = place_of(desk.ws, '10-crop testing', material['id'], kind='boundary')
    assert read_ == [] and place['status'] == 'source_unavailable'
    assert (place['evidence_id'], place['text'], place['page'], place['ranges']) == (None, None, None, [])


def test_a_place_in_a_paper_with_a_page_layout_names_its_block(desk):
    from memorive.documents.processing.document_structure.bundle import build_bundle
    from tests.modules.document_processing.made_pdf import text_pdf
    folder = Path(desk.ws.store.root).parent / 'library'
    folder.mkdir(exist_ok=True)
    lines = ['Samples were incubated at 37 C for 20 minutes.', '', 'The assay ran twice on each plate.']
    pdf = text_pdf(folder / 'paper.pdf', lines)
    rawmd = folder / 'paper.md'
    # A layout block is a line of the page with its line end: it is placed in an excerpt that goes on after it.
    rawmd.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    build_bundle(pdf, rawmd, folder / 'structure', {'mode': 'native'})
    material = desk.ws.index.add_library_file(
        'default', path=rawmd, root=folder, external_id='laid-out', expected_hash=hashlib.sha256(rawmd.read_bytes()).hexdigest(),
        title='Paper', material_layer='cleaned', source_content_hash=hashlib.sha256(pdf.read_bytes()).hexdigest(),
        structure_bundle=folder / 'structure')
    (place,), _read = place_of(desk.ws, 'incubated at 37 C', material['id'], kind='method')
    ref, = desk.ws.index.read(place['evidence_id'], 'default')['structure_refs']
    assert (place['structure_id'], place['block_id']) == (ref['structure_id'], ref['block_id'])
    assert 'row' not in place and place['status'] == 'quote_found'


def test_a_card_material_keeps_its_job_and_finds_its_version_by_it(desk):
    listed = desk.versions / SOURCE.lower() / 'paper.json'
    paper = json.loads(listed.read_text(encoding='utf-8'))
    # Another job wrote the same bytes as card b.md; the library registered them again as revision 3.
    again = dict(next(v for v in paper['versions'] if v['card_version_id'] == SECOND), revision=3,
                 card_version_id='0' * 64, job_id='another-job', parent_card_version_id=SECOND)
    listed.write_text(json.dumps(dict(paper, versions=paper['versions'] + [again])), encoding='utf-8')
    card = SAMPLES / 'cards' / 'b.md'
    added = lambda job: desk.ws.index.add_library_file(
        desk.card_only, path=card, root=SAMPLES, external_id=f'card:{job}', expected_hash=hashlib.sha256(card.read_bytes()).hexdigest(),
        title='card', document_id='doc_' + SOURCE.lower(), source_content_hash=SOURCE, material_layer='card', job_id=job)
    held = lambda *materials: desk.ws.paper_reading.held(desk.card_only, SOURCE, list(materials))
    by_job, other_job = added('sample-job-b'), added('another-job')
    assert (by_job['job_id'], other_job['job_id']) == ('sample-job-b', 'another-job')
    assert (held(by_job)['card_version_id'], held(by_job)['matched_by']) == (SECOND, 'job_and_card_hash')
    assert [v['revision'] for v in held(other_job)['readable_history']] == [3]
    assert held(dict(by_job, job_id='no-such-job'))['card_version_id'] is None
    # A material added before materials kept their job: the lowest revision with the card's bytes.
    old = desk.ws.store.get('artifact', desk.materials[desk.card_only, 'card'])
    assert 'job_id' not in old and (held(old)['card_version_id'], held(old)['matched_by']) == (SECOND, 'card_hash_only')
