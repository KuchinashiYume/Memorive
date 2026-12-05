"""PDF pages as Markdown (engines/pdfium): headings, paragraphs, tables, exponents, margins, turned pages.

Every PDF is made up for its test (made_pdf.py), so each word stands exactly where the test says.
"""
from __future__ import annotations

import re

import pytest

from memorive.documents.processing.engines.pdfium import read_markdown
from tests.modules.document_processing.made_pdf import BOLD, HELVETICA, MadePdf, width

PROSE = ['The contact angle of every sample was measured three times at room', 'temperature, and the mean of the three runs is given here. The spread',
         'between the runs stayed below two degrees in all of the samples that', 'were prepared for this made-up study, so it is left out below.']


def convert(pdf, tmp_path):
    return read_markdown(pdf.save(tmp_path / 'made.pdf'))


def blocks(text):
    return [block for block in re.split(r'\n\s*\n', text) if block.strip()]


def prose(page, y, x=72, texts=PROSE, **kw):
    return page.lines(x, y, texts, **kw)


# ---- order and paragraphs

def test_two_columns_are_read_one_after_the_other(tmp_path):
    pdf = MadePdf()
    page = pdf.page()
    prose(page, 700, 50, ['The left column starts the', 'text of this page and it', 'goes on for three lines.'], size=10)
    prose(page, 700, 320, ['The right column comes after', 'the left one is read to its', 'very last line of words.'], size=10)
    text = convert(pdf, tmp_path).markdown[0]
    assert text.index('goes on for three lines') < text.index('The right column comes')


def test_a_paragraph_stays_one_block_and_an_indented_line_starts_the_next(tmp_path):
    pdf = MadePdf()
    page = pdf.page()
    y = prose(page, 700)
    page.text(92, y, 'A second paragraph begins with an indented line, as it does in most', 11)
    prose(page, y - 13.2, texts=['journals; its further lines stand at the margin again, like the lines of', 'the paragraph above it.'])
    text = convert(pdf, tmp_path).markdown[0]
    assert [b.split()[0] for b in blocks(text)] == ['The', 'A']
    assert 'stayed below two degrees' in blocks(text)[0]


def test_a_name_at_the_start_of_a_line_does_not_break_the_sentence(tmp_path):
    pdf = MadePdf()
    prose(pdf.page(), 700, texts=['The measurements were repeated by the group of Anna Maria Sample and', 'Roberts in the second year of the project, and they found the same',
                                  'values for every one of the made-up samples in the collection.'])
    assert len(blocks(convert(pdf, tmp_path).markdown[0])) == 1


def test_a_word_broken_at_the_end_of_a_line_is_one_word_again(tmp_path):
    pdf = MadePdf()
    soft = pdf.font('Helvetica', text_map={**{n: chr(n) for n in range(32, 127)}, 45: '­'})
    page = pdf.page()
    page.text(72, 700, 'The instru-', 11, soft)
    page.text(72, 686.8, 'mental noise was low in all the runs that were kept for the analysis.', 11)
    assert 'The instrumental noise was low' in convert(pdf, tmp_path).markdown[0]


def test_entries_of_a_reference_list_are_blocks_of_their_own(tmp_path):
    pdf = MadePdf()
    page = pdf.page()
    page.text(72, 720, 'References', 13, BOLD)
    y = 700
    for number in (1, 2, 3):
        page.text(72, y, f'[{number}] A. Sample and B. Person. A made-up title about contact angles and the', 10)
        page.text(88, y - 12, f'spread of their values. Journal of Made-up Results, {number}, 10-20, 201{number}.', 10)
        y -= 24
    found = blocks(convert(pdf, tmp_path).markdown[0])
    assert found[0] == '## References'
    assert [b[:3] for b in found[1:]] == ['[1]', '[2]', '[3]']


# ---- headings

def test_numbered_and_named_headings_become_headings_and_list_items_do_not(tmp_path):
    pdf = MadePdf()
    page = pdf.page()
    page.text(72, 760, 'Abstract', 12, BOLD)
    y = prose(page, 742)
    page.text(72, y - 10, '1 Introduction', 13, BOLD)
    y = prose(page, y - 28)
    page.text(72, y - 10, '1.1 Aim of the study', 11, BOLD)
    y = prose(page, y - 28)
    prose(page, y - 4, texts=['2. We trained seven versions of the same model, and the runs differed', 'only in the order of the samples that were shown to them.'])
    text = convert(pdf, tmp_path).markdown[0]
    assert re.findall(r'(?m)^#+ .*', text) == ['## Abstract', '## 1 Introduction', '### 1.1 Aim of the study']
    assert '2. We trained seven versions' in text


def test_a_heading_with_symbols_and_its_subsections(tmp_path):
    pdf = MadePdf()
    page = pdf.page()
    page.text(72, 780, '1 Introduction', 11, BOLD)
    y = prose(page, 762)
    x = page.text(72, y - 10, '2 The ', 11, BOLD)
    page.text(page.text(x, y - 10, 'H to WW ', 11), y - 10, 'channel', 11, BOLD)
    y = prose(page, y - 28)
    page.text(72, y - 10, '2.1 Samples', 11, BOLD)
    prose(page, y - 28)
    text = convert(pdf, tmp_path).markdown[0]
    assert re.findall(r'(?m)^#+ .*', text) == ['## 1 Introduction', '## 2 The H to WW channel', '### 2.1 Samples']


def test_a_row_of_values_and_a_footnote_sign_are_no_headings(tmp_path):
    """A heading is a section and no text: such a line would be lost."""
    pdf = MadePdf()
    page = pdf.page()
    y = prose(page, 780)
    page.text(72, y - 14, '1 EcoRI 164 108,499', 11)
    page.text(72, y - 44, '# Gaps between two parts of the made-up sequence.', 9)
    text = convert(pdf, tmp_path).markdown[0]
    assert not re.search(r'(?m)^#', text)
    assert '1 EcoRI 164 108,499' in text and '# Gaps between two parts' in text


def test_the_last_word_of_a_paragraph_is_no_heading(tmp_path):
    pdf = MadePdf()
    prose(pdf.page(), 700, texts=['The spectrum was corrected for the noise of the detector and for the', 'background.'])
    assert '#' not in convert(pdf, tmp_path).markdown[0]


def test_a_heading_on_two_lines_is_one_heading(tmp_path):
    pdf = MadePdf()
    page = pdf.page()
    page.text(72, 720, '1 Detection of made-up objects in the', 14, BOLD)
    page.text(72, 703, 'pictures of the collection', 14, BOLD)
    prose(page, 680)
    assert blocks(convert(pdf, tmp_path).markdown[0])[0] == '## 1 Detection of made-up objects in the pictures of the collection'


def test_chinese_text_keeps_its_order_and_its_sections(tmp_path):
    """Chinese has no spaces between words: one word fills a line."""
    pdf = MadePdf()
    han = '引言膜生物反应器在污水处理中的应用越来越广泛其出水质稳定占地面积小，。研究方法结果'
    codes = {ch: n for n, ch in enumerate(dict.fromkeys(han), 33)}
    font = pdf.font('MadeHan', names={n: f'g{n}' for n in codes.values()},
                    text_map={**{n: ch for ch, n in codes.items()}, 32: ' '})
    page = pdf.page()
    page.text(72, 720, '1 ', 14)
    page.text(90, 720, bytes(codes[ch] for ch in '引言'), 14, font)
    for k, line in enumerate(('膜生物反应器在污水处理中的应用越来越广泛，其出水水质稳定，占地', '面积小。')):
        page.text(72, 690 - 14 * k, bytes(codes[ch] for ch in line), 10.5, font)
    text = convert(pdf, tmp_path).markdown[0]
    assert re.sub(r'\s', '', text).endswith('膜生物反应器在污水处理中的应用越来越广泛，其出水水质稳定，占地面积小。')
    assert '�' not in text


# ---- exponents

def exponent(page, x, y, base, raised, size=11, rise=4):
    x = page.text(x, y, base, size)
    return page.text(x, y + rise, raised, size * .65)


def test_a_raised_number_is_an_exponent_and_a_lowered_one_is_not(tmp_path):
    pdf = MadePdf()
    page = pdf.page()
    x = exponent(page, 72, 700, 'The sample held 10', '-3')
    x = page.text(x + 3, 700, 'mol of NH', 11)
    page.text(x, 697.5, '3', 7)
    page.text(x + 8, 700, 'at the start of every run.', 11)
    text = convert(pdf, tmp_path).markdown[0]
    assert '10<sup>-3</sup> mol of NH3' in text


def test_a_raised_sign_is_no_exponent(tmp_path):
    pdf = MadePdf()
    page = pdf.page()
    x = exponent(page, 72, 700, 'It was kept at 21 ', '°', rise=3)
    page.text(x, 700, 'C for the whole night.', 11)
    assert '<sup>' not in convert(pdf, tmp_path).markdown[0]


def test_an_index_in_the_upper_part_of_a_fraction_is_no_exponent(tmp_path):
    pdf = MadePdf()
    page = pdf.page()
    x = page.text(72, 700, 'The share is', 11)
    x = page.text(x + 4, 705, 'k', 11)
    page.text(x, 703.4, '1', 7)                 # lower than its k, higher than the line
    assert '<sup>1</sup>' not in convert(pdf, tmp_path).markdown[0]


def test_chunking_writes_the_exponent_with_a_caret(tmp_path):
    from memorive.documents.processing.document_chunk_chunk import _strip
    pdf = MadePdf()
    page = pdf.page()
    x = exponent(page, 72, 700, 'About 10', '15')
    page.text(x + 3, 700, 'particles were counted in the made-up sample.', 11)
    assert '10^15 particles' in _strip(convert(pdf, tmp_path).markdown[0], keep_br=False)


# ---- tables

def table(page, y, rows, columns=(72, 200, 280, 360), rules=True, step=14):
    if rules:
        page.rule(72, 420, y + 14)
    for k, row in enumerate(rows):
        for x, cell in zip(columns, row):
            page.text(x, y, cell, 10)
        if rules and k == 0:
            page.rule(72, 420, y - 4)
        y -= step
    if rules:
        page.rule(72, 420, y + step - 5)
    return y


ROWS = [('Method', 'Runs', 'Angle', 'Error'), ('Plain glass', '12', '27.94', '7.76'), ('Coated glass', '14', '25.03', '-0.92'),
        ('Steel', '9', '21.50', '6.05')]


def test_a_ruled_table_has_one_row_per_line_and_its_header(tmp_path):
    pdf = MadePdf()
    page = pdf.page()
    y = prose(page, 760)
    table(page, y - 30, ROWS)
    text = convert(pdf, tmp_path).markdown[0]
    assert '| Method | Runs | Angle | Error |\n|---|---|---|---|\n| Plain glass | 12 | 27.94 | 7.76 |' in text
    assert '| Coated glass | 14 | 25.03 | -0.92 |' in text


def test_a_table_without_rules_never_shows_a_row_of_values_as_its_header(tmp_path):
    pdf = MadePdf()
    page = pdf.page()
    y = prose(page, 760)
    table(page, y - 30, ROWS[1:] + [('Wood', '8', '30.10', '8.20')], rules=False)
    text = convert(pdf, tmp_path).markdown[0]
    assert '|  |  |  |  |\n|---|---|---|---|\n| Plain glass | 12 | 27.94 | 7.76 |' in text
    assert '| Wood | 8 | 30.10 | 8.20 |' in text


def test_the_labels_between_the_grid_lines_of_a_diagram_are_no_table(tmp_path):
    pdf = MadePdf()
    page = pdf.page()
    y = prose(page, 760)
    for k in range(5):
        page.rule(100, 420, y - 40 - 28 * k)
    for k, label in enumerate(('20 layers', 'plain-20', 'plain-32', 'plain-44', 'plain-56', '56 layers', 'iter 10')):
        page.text(300, y - 52 - 15 * k, label, 9)
    page.text(110, y - 97, '5', 9)
    text = convert(pdf, tmp_path).markdown[0]
    assert '|' not in text and 'plain-44' in text


def test_an_empty_cell_leaves_the_other_values_in_their_columns(tmp_path):
    pdf = MadePdf()
    page = pdf.page()
    y = prose(page, 760)
    table(page, y - 30, [*ROWS, ('Wood', '', '30.10', '')])
    assert '| Wood |  | 30.10 |  |' in convert(pdf, tmp_path).markdown[0]


def test_a_numbered_list_is_no_table(tmp_path):
    pdf = MadePdf()
    page = pdf.page()
    y = prose(page, 760)
    for k in range(5):
        page.text(72, y - 12 * k, f'{16 + k}.', 10)
        page.text(100, y - 12 * k, 'A. Sample, Made-up Letters', 10)
        page.text(260, y - 12 * k, f'{70 + k}', 10)
        page.text(300, y - 12 * k, f'{1990 + k}', 10)
    assert '|---' not in convert(pdf, tmp_path).markdown[0]


LEFT = ['The deeper network was trained in the same way as', 'the shorter one, with the same rate and the same',
        'number of steps, and its training error fell to a', 'value below one percent at the end of the run.',
        'Its test error, though, is higher than that of the', 'shorter network on the same data, although both']
REST = ['have a similar training error. We argue that this', 'is because the deeper network overfits the small',
        'made-up data set that it was trained on here.']


@pytest.mark.parametrize('cut', [True, False])
def test_a_sentence_broken_by_a_table_at_the_top_of_the_next_column_is_one_paragraph(tmp_path, cut):
    """cut: the left column ends inside the sentence; otherwise with a full stop, and the table stays between."""
    pdf = MadePdf()
    page = pdf.page()
    prose(page, 700, 50, LEFT[:-1] + ([LEFT[-1]] if cut else [LEFT[-1] + '.']), size=10)
    y = 700
    page.rule(320, 540, y + 14)
    for k, row in enumerate([('Network', 'Layers', 'Error'), ('Shorter', '110', '6.43'), ('Deeper', '1202', '7.93')]):
        for x, cell in zip((320, 420, 480), row):
            page.text(x, y, cell, 10)
        if k == 0:
            page.rule(320, 540, y - 4)
        y -= 14
    page.rule(320, 540, y + 9)
    page.text(320, y - 12, 'Table 1. Made-up test errors of the two networks.', 9)
    prose(page, y - 40, 320, REST, size=10)
    text = convert(pdf, tmp_path).markdown[0]
    table = text.index('| Network')
    if cut:
        assert 'although both\nhave a similar training error' in text and table > text.index('trained on here.')
    else:
        assert text.index('although both.') < table < text.index('have a similar training error')


# ---- margins

def test_running_heads_and_page_numbers_go_and_the_text_stays(tmp_path):
    pdf = MadePdf()
    for number in range(1, 6):
        page = pdf.page()
        page.text(72, 805, 'Journal of Made-up Results 12 (2020)', 9)
        page.text(290, 30, str(number), 9)
        prose(page, 700, texts=[f'Page {number} reports that the angle was {20 + number}.5 degrees in the made-up runs', *PROSE[1:]])
    found = convert(pdf, tmp_path).markdown
    assert all('Journal of Made-up' not in text for text in found)
    assert ['2%d.5' % n in text for n, text in enumerate(found, 1)] == [True] * 5
    assert not any(re.search(r'(?m)^\d$', text) for text in found)


def test_a_manuscripts_line_numbers_go_and_a_column_of_numbers_stays(tmp_path):
    manuscript, report = MadePdf(), MadePdf()
    for start in (1, 31, 61):
        page = manuscript.page()
        for k in range(30):
            page.text(40, 780 - 22 * k, str(start + k), 8)
            page.text(72, 780 - 22 * k, PROSE[k % 4], 11)
    document = convert(manuscript, tmp_path)
    assert document.line_numbers
    assert not any(re.search(r'(?m)^\d+ ', text) for text in document.markdown)

    for n in range(3):
        page = report.page()
        prose(page, 780)
        if n == 1:
            for k in range(24):
                page.text(72, 700 - 14 * k, str(k + 1), 10)
                page.text(160, 700 - 14 * k, f'{k}.25', 10)
    document = convert(report, tmp_path)
    assert not document.line_numbers and '23.25' in document.markdown[1]


@pytest.mark.parametrize('cells', [('polymer film', '41.5', '0.2'), ('A made-up title that is long enough to look like a line of text', '2001')],
                         ids=['numbers', 'a long title and a year'])
@pytest.mark.parametrize('pages, below', [(1, False), (1, True), (3, False)], ids=['one page', 'one page with text', 'three pages'])
def test_the_numbers_of_a_table_are_no_line_numbers(tmp_path, pages, below, cells):
    """A supplement can be one table, its samples numbered from 101 to 125 and on: no page of it is a manuscript."""
    pdf = MadePdf()
    for number in range(pages):
        page = pdf.page()
        page.text(72, 790, 'Table S1. Samples', 11)
        for row in range(25):
            index = str(101 + number * 25 + row)
            page.text(71 - width(index, 10), 760 - 18 * row, index, 10)
            for x, cell in zip((90, 430, 500), cells):
                page.text(x, 760 - 18 * row, cell, 10)
        if below:
            prose(page, 270)
    document = convert(pdf, tmp_path)
    assert not document.line_numbers
    for number, text in enumerate(document.markdown):
        assert re.search(rf'(?m)^\W*{117 + number * 25}\b.*{re.escape(cells[0][:8])}', text), text[:400]


def test_the_numbers_beside_two_columns_are_line_numbers(tmp_path):
    pdf = MadePdf()
    for start in (1, 31, 61):
        page = pdf.page()
        for k in range(30):
            page.text(30, 780 - 22 * k, str(start + k), 8)
            page.text(60, 780 - 22 * k, PROSE[k % 4][:44], 9)
            page.text(320, 780 - 22 * k, PROSE[(k + 1) % 4][:44], 9)
            page.text(560, 780 - 22 * k, str(start + k), 8)
    assert convert(pdf, tmp_path).line_numbers


@pytest.mark.parametrize('columns', [1, 2], ids=['one column', 'two columns'])
@pytest.mark.parametrize('stamped', [False, True], ids=['a table without line numbers', 'line numbers beside the table too'])
def test_the_numbers_of_a_table_in_a_manuscript_stay(tmp_path, columns, stamped):
    """The text of a manuscript has line numbers; its table on a page of its own has the numbers of its samples."""
    pdf = MadePdf()
    for start in (1, 31, 61):
        page = pdf.page()
        for k in range(30):
            page.text(48 - width(str(start + k), 8), 780 - 22 * k, str(start + k), 8)
            for x, width_ in ((60, 44), (320, 44)) if columns == 2 else ((60, 80),):
                page.text(x, 780 - 22 * k, PROSE[(k + x) % 4][:width_], 9)
    page = pdf.page()
    for row in range(25):
        if stamped:
            page.text(48 - width(str(91 + row), 8), 760 - 18 * row, str(91 + row), 8)
        page.text(72 - width(str(row + 11), 10), 760 - 18 * row, str(row + 11), 10)
        for x, cell in ((100, 'polymer film'), (300, f'{row}.5'), (420, '0.2')):
            page.text(x, 760 - 18 * row, cell, 10)
    document = convert(pdf, tmp_path)
    assert document.line_numbers
    assert not any(re.search(r'(?m)^\d+ [a-z]', text) for text in document.markdown[:3])
    table = document.markdown[3]
    assert all(re.search(rf'(?m)^\W*{row}\b\W+polymer film', table) for row in range(11, 36)), table[:600]
    assert not re.search(r'\b(91|102|115)\b', table)


# ---- turned pages and sideways text

@pytest.mark.parametrize('rotate', [0, 90])
def test_a_page_whose_text_runs_sideways_is_read_upright(tmp_path, rotate):
    pdf = MadePdf()
    page = pdf.page(rotate=rotate)
    for k, row in enumerate([('Sample', 'Runs', 'Angle'), *[(f'Made-up sample {n}', str(n), f'{20 + n}.75') for n in range(1, 6)]]):
        for y, cell in zip((90, 260, 360), row):
            page.text(100 + 14 * k, y, cell, 10, up=(0, 1))
    text = convert(pdf, tmp_path).markdown[0]
    assert '| Made-up sample 3 | 3 | 23.75 |' in text


def test_a_label_along_an_axis_does_not_get_into_the_text(tmp_path):
    pdf = MadePdf()
    page = pdf.page()
    prose(page, 700)
    page.text(40, 300, 'error (%)', 9, up=(0, 1))
    text = convert(pdf, tmp_path).markdown[0]
    assert blocks(text)[-1].endswith('error (%)') and '<sup>' not in text


# ---- figures

def figure(page, x, y, count=8):
    for k in range(count):
        page.text(x, y - 14 * k, f'conv {k}, 64', 6)


def test_the_labels_of_a_figure_are_one_block(tmp_path):
    pdf = MadePdf()
    page = pdf.page()
    y = prose(page, 780)
    for k in range(8):
        page.box(90, y - 40 - 14 * k, 150, y - 30 - 14 * k)
    figure(page, 95, y - 38)
    page.text(72, y - 170, 'Figure 1. The made-up network of the study and its eight layers in order.', 10)
    found = blocks(convert(pdf, tmp_path).markdown[0])
    assert len(found) == 3
    assert found[1].startswith('<!-- Start of picture text -->\nconv 0, 64') and found[1].endswith('<!-- End of picture text -->')
    assert found[2].startswith('Figure 1.')


def test_short_lines_away_from_any_drawing_are_one_block_of_text(tmp_path):
    pdf = MadePdf()
    page = pdf.page()
    y = prose(page, 780)
    figure(page, 95, y - 38)
    found = blocks(convert(pdf, tmp_path).markdown[0])
    assert len(found) == 2 and found[1].startswith('conv 0, 64')


# ---- pages

def test_every_page_has_its_text_and_an_empty_page_has_none(tmp_path):
    pdf = MadePdf()
    prose(pdf.page(), 700)
    pdf.page()
    prose(pdf.page(), 700)
    document = convert(pdf, tmp_path)
    assert [bool(text) for text in document.markdown] == [True, False, True]
    assert [page.chars > 0 for page in document.pages] == [True, False, True]


def test_more_pages_than_the_document_is_kept_open_for(tmp_path):
    """PDFium is closed and opened again every few pages; fonts and text must not mix."""
    pdf = MadePdf()
    for number in range(20):
        page = pdf.page()
        page.text(72, 700, f'Page {number} holds the value {number}.125 and no other.', 11, BOLD if number % 2 else HELVETICA)
    assert [f'{n}.125' in text for n, text in enumerate(convert(pdf, tmp_path).markdown)] == [True] * 20
