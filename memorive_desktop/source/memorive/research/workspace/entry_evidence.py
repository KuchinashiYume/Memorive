"""Where an anchor of a card version's entry stands in the paper's text a project holds: the entry locations of
the data contract (4.1), for memo.read_entry_evidence (paper_reading.py).

Only the project's own materials of the paper are read, its cleaned text first, then its original conversion, each
while its files keep the hash they were indexed with (evidence.py's read; a material that cannot be read now is a
place of status source_unavailable). The anchor's quote is looked up in the text of each page, its excerpts one after
the other: an excerpt ends after 1800 characters, and a long page's table may go on in the next excerpt, under the
header and caption of the one before. A card copies its quotes from the passages chunking writes, which keep no line
ends inside a paragraph and write a superscript number as ^ (document_chunk_chunk.py), so a quote is found with spaces
aside and a superscript either way it is written (occurrences). A quote that begins or ends with a digit is not found
inside a longer number.
Several places are narrowed by what the card version's evidence for the anchor says: its row, then its table, then
its page. What is left is one place, or candidates. A place whose ranges stand in two excerpts is given as one
location in each, with the same status and missing, the quote's first; one without the quote holds the header or
caption.

A place in a table is located as far as the text shows it: the row header, the header of the value's column, the
table's caption and the condition in that caption. A caption stands above or below its table, on the side the
page's captions stand on. A condition elsewhere in the excerpt, such as another table's caption on the same page, is
no condition of this row. A value in a table whose row or column is not found is a candidate, and a value cell is
only a table's. Ranges count code points of the excerpt's text, end not included, and the text is given as it is,
with its spaces, line ends, tags and normal form: the quote's range is where the text has the quote, as it writes
it. A material with a page layout gives the layout block the quote is in.
"""
from __future__ import annotations

import re

from memorive.documents.processing.chinese_structure import HAN
from memorive.research.workspace.evidence import checking_each_file_once

# The text an anchor is looked for in, in this order: the cleaned text says it as the passages do.
TEXT_LAYERS = ('cleaned', 'original')
CAPTION = re.compile(r'\s*(?:Table|Tab\.|表)\s*[0-9A-Za-z]')
SEPARATOR = re.compile(r'\s*\|?(\s*:?-+:?\s*\|)+\s*(:?-+:?\s*)?')


class EntryEvidence:
    def __init__(self, index):
        self.index = index  # evidence.EvidenceIndex

    def locate(self, project, record, entry, anchor, materials):
        """(locations, ids of the materials read) of one anchor of an entry of the version record; materials:
        {layer: [material]} of the paper in the project. An anchor with no quote reads nothing, and a material that
        cannot be read now is no material read."""
        quote = anchor['quote']
        if not quote:
            return [], []
        held = next((e for e in entry.get('evidence') or [] if e.get('anchor_id') == anchor['anchor_id']), {})
        read, unavailable = [], []
        with checking_each_file_once():
            for layer in TEXT_LAYERS:
                for material in materials.get(layer, []):
                    base = {'project_id': project, 'source_sha256': record['source_sha256'],
                            'card_version_id': record['card_version_id'], 'entry_id': entry['entry_id'],
                            'anchor_id': anchor['anchor_id'], 'artifact_id': material['id'],
                            'content_hash': material['content_hash']}
                    try:
                        rows = self.excerpts(project, material)
                    except (OSError, ValueError):  # the file changed or cannot be read now
                        unavailable.append(dict(base, evidence_id=None, text=None, page=None,
                                                offset_unit='unicode_code_point', ranges=[],
                                                status='source_unavailable', missing=[]))
                        continue
                    read.append(material['id'])
                    texts = [(run, page_text(run)) for run in pages(rows)]
                    found = narrowed([(run, text, span) for run, text in texts for span in occurrences(text, quote)],
                                     held)
                    if found:
                        return [dict(base, **part) for run, text, span in found
                                for part in self._place(project, material, run, text, span, quote, held, entry['kind'],
                                                        unique=len(found) == 1)], read
        return unavailable, read

    def excerpts(self, project, material):
        """The excerpts of a material (not its card fields), once its files are checked unchanged."""
        with self.index.store.read() as db:
            rows = [dict(r) for r in db.execute(
                "SELECT id,text,page,line_start,line_end FROM chunks WHERE artifact_id=? AND project=? AND id NOT LIKE 'evf_%' "
                "ORDER BY page,line_start,id", (material['id'], project))]
            if rows:  # every excerpt of a material rests on the same files: reading one checks them
                self.index.read(rows[0]['id'], project, db=db)
        return rows

    def _place(self, project, material, run, text, span, quote, held, kind, *, unique):
        """The locations of one place of the quote at span (start, end) of a page's text (run: its excerpts), with
        its ranges, status and what is missing: in a table, the row and column header of a value (row_name,
        col_name) and a table other than the card's (table), each of which leaves the place a candidate; anywhere,
        the condition the evidence or a key number needs (condition). One location for each excerpt the ranges stand
        in."""
        ranges = place_ranges(text, span, quote, held, kind)
        located = {r['role'] for r in ranges}
        at = span[0]
        table = table_at(text, at)
        missing = []
        if table and (kind == 'key_data' or 'value_cell' in located):
            missing += [name for name, role in (('row_name', 'row_header'), ('col_name', 'column_header'))
                        if role not in located]
        if (kind == 'key_data' or held.get('condition')) and not {'table_caption', 'method_qualifier'} & located:
            missing.append('condition')
        if table and held.get('table') and table['caption'] and not _in_table(text, at, held['table']):
            missing.append('table')
        if not unique or {'row_name', 'col_name', 'table'} & set(missing):
            status = 'candidate'
        elif table and not missing and {'row_header', 'column_header'} <= located:
            status = 'table_cell_located'
        elif missing:  # the condition alone
            status = 'quote_found_condition_pending'
        else:
            status = 'quote_found'
        value = next((r for r in ranges if r['role'] == 'value_cell'), None)
        cell = cell_of(text, value['start']) if value else {}
        parts = []
        for row, offset in run:
            local = [{'start': max(r['start'], offset) - offset, 'end': min(r['end'], offset + len(row['text'])) - offset,
                      'role': r['role']} for r in ranges
                     if max(r['start'], offset) < min(r['end'], offset + len(row['text']))]
            if local:
                parts.append({'evidence_id': row['id'], 'text': row['text'], 'page': row['page'],
                              'offset_unit': 'unicode_code_point', 'ranges': local,
                              **self._layout(project, material, row, local, cell), 'status': status,
                              'missing': list(missing)})
        return sorted(parts, key=lambda part: part['ranges'][0]['role'] != 'quote')  # the quote's excerpt first

    def _layout(self, project, material, row, ranges, cell):
        """structure_id and block_id of the page layout block of the excerpt that holds the quote (or else the first
        range), when the material has a layout; with the value cell in this excerpt, its row and col in the table
        (from 0, the header row 0, the separator row not counted)."""
        if not material.get('structure_binding'):
            return {}
        try:
            refs = self.index.read(row['id'], project).get('structure_refs') or []
        except (OSError, ValueError):  # the layout cannot be read now: the place stands without it
            return {}
        main = next((r for r in ranges if r['role'] == 'quote'), ranges[0])
        ref = next((r for r in refs if r['character_start'] <= main['start']
                    and main['end'] <= r['character_start'] + r['character_count']), None)
        if ref is None:
            return {}
        has_value = any(r['role'] == 'value_cell' for r in ranges)
        return {'structure_id': ref['structure_id'], 'block_id': ref['block_id'], **(cell if has_value else {})}


def pages(rows):
    """The excerpts of a material, in order, as runs that make up a page's text: [(excerpt, its offset in the run's
    text)] for excerpts of one page whose lines follow on; one without line numbers is a run of its own."""
    runs = []
    for row in rows:
        last = runs[-1][-1][0] if runs else None
        if (last is not None and last['page'] == row['page'] and last['line_end'] is not None
                and last['line_end'] + 1 == row['line_start']):
            runs[-1].append((row, runs[-1][-1][1] + len(last['text']) + 1))
        else:
            runs.append([(row, 0)])
    return runs


def page_text(run):
    return '\n'.join(row['text'] for row, _offset in run)


# A superscript chunking writes as ^ and a number (document_chunk_chunk.py, _preserve_numeric_superscript); of
# every other superscript or subscript it drops the tags.
_NUMBER = r'[+\-−]?\d+(?:[.,]\d+)?'
_NUMERIC_SUP = re.compile(rf'<sup\b[^<>]*>\s*{_NUMBER}\s*(</sup\s*>)')
_OPEN = rf'(?:<sub\b[^<>]*>|<sup\b(?![^<>]*>\s*{_NUMBER}\s*</sup\s*>)[^<>]*>)'
_TAGS = rf'(?:{_OPEN}|</su[bp]\s*>)*'
_CARET = rf'(?:\^|<sup\b[^<>]*>\s*(?={_NUMBER}\s*</sup\s*>))'
_HAN = re.compile(f'[{HAN}]')


def occurrences(text, quote):
    """(start, end) of each place of the quote in text, as written there. Spaces aside: a run of spaces or line ends
    in the quote stands for any such run, and two Han characters of the quote may stand apart by one (chunking joins
    them). A superscript either way: a ^ in the quote may be a superscript number, which only a ^ stands for, and the
    tags of any other superscript or subscript may stand between two characters; a place takes in the tags that open
    before its first character and close after its last. A quote that begins or ends with a digit is not taken inside
    a longer number."""
    words = quote.split()
    if not words:
        return []
    pattern = re.compile(rf'((?:{_OPEN})*)' + (_TAGS + r'\s+' + _TAGS).join(map(_word_pattern, words))
                         + r'((?:</su[bp]\s*>)*)')
    numbers = None
    found, match = [], pattern.search(text)
    while match:
        first, last = match.end(1), match.start(2)  # the quote's own first character and the end of its last
        if numbers is None:
            numbers = [(m.start(), m.start(1)) for m in _NUMERIC_SUP.finditer(text)]
        # A place that begins inside a superscript number and goes on after it is no place of the quote: chunking
        # wrote that number with a ^ before it.
        if not (words[0][0].isdigit() and _number_goes_on(text, first - 1, -1)) and not (
                words[-1][-1].isdigit() and _number_goes_on(text, last, 1)) and not any(
                opens < first <= closes < last for opens, closes in numbers):
            found.append(match.span())
        match = pattern.search(text, first + 1)
    return found


def _word_pattern(word):
    parts = []
    for n, ch in enumerate(word):
        if n:
            parts.append(_TAGS + r'(?:\s+' + _TAGS + ')?' if _HAN.match(word[n - 1]) and _HAN.match(ch) else _TAGS)
        parts.append(_CARET if ch == '^' else re.escape(ch))
    return ''.join(parts)


def _number_goes_on(text, i, step):
    """Whether a number goes on at text[i], i - 1 before it (step -1) or i after it (step 1): a digit there, or a
    point or comma and a digit."""
    if not 0 <= i < len(text):
        return False
    j = i + step
    return text[i].isdigit() or (text[i] in '.,' and 0 <= j < len(text) and text[j].isdigit())


def narrowed(found, held):
    """The places (run, text, span) of a quote the card version's evidence picks out: those in its row, then those
    in its table, then those on its page, each only when the evidence names it and some place has it."""
    for name, keep in (('row_name', lambda run, text, span: _row_name(text, span[0]) == _plain(held['row_name'])),
                       ('table', lambda run, text, span: _in_table(text, span[0], held['table'])),
                       ('page', lambda run, text, span: run[0][0]['page'] == held['page'])):
        if len(found) > 1 and held.get(name) is not None:
            found = [place for place in found if keep(*place)] or found
    return found


def place_ranges(text, span, quote, held, kind):
    """The ranges of one place, the quote at span (start, end) of text: the quote; the ranges of the version's
    evidence inside its quote (a value cell, a row header), moved with it when the text writes the quote in as many
    code points as the quote and they stand in a table row here; and what the text shows around it. In a table: the
    value cell when the quote is one, the row header the evidence names, the header of the value's column (the one
    the evidence names, when it names one) and the evidence's condition in the table's caption. Out of a table: a
    table caption the quote is in, a boundary condition the quote states, or the evidence's condition inside it."""
    at, end = span
    ranges = [{'start': at, 'end': end, 'role': 'quote'}]
    of_quote = next((r for r in held.get('ranges') or [] if r['role'] == 'quote'), None)
    if of_quote and of_quote['end'] - of_quote['start'] == len(quote) == end - at:
        moved = [{'start': at + r['start'] - of_quote['start'], 'end': at + r['end'] - of_quote['start'],
                  'role': r['role']} for r in held['ranges']
                 if r['role'] != 'quote' and of_quote['start'] <= r['start'] and r['end'] <= of_quote['end']]
        ranges += [r for r in moved if table_at(text, r['start'])]  # a cell and a row header are a table's
    condition = _plain(held.get('condition'))
    table = table_at(text, at)
    if table:
        cells = _cells(text, table['line'])
        roles = {r['role'] for r in ranges}
        if 'value_cell' not in roles and (at, end) in cells:  # the quote is the cell itself
            ranges.append({'start': at, 'end': end, 'role': 'value_cell'})
        if 'row_header' not in roles and held.get('row_name') and cells and _said(text, cells[0]) == _plain(held['row_name']):
            ranges.append({'start': cells[0][0], 'end': cells[0][1], 'role': 'row_header'})
        value = next((r for r in ranges if r['role'] == 'value_cell'), None)
        column = next((n for n, (s, e) in enumerate(cells) if value and s <= value['start'] and value['end'] <= e), None)
        header = _cells(text, table['header']) if table['header'] else []
        if column is not None and column < len(header) and (
                not held.get('col_name') or _said(text, header[column]) == _plain(held['col_name'])):
            ranges.append({'start': header[column][0], 'end': header[column][1], 'role': 'column_header'})
        if condition and table['caption']:
            ranges += _found_in(text, table['caption'], condition, 'table_caption')
        return ranges
    lines = _lines(text)
    if any(t['caption'] is not None and lines[t['caption']] == _line(text, at) for t in _tables(text, lines)):
        ranges.append({'start': at, 'end': end, 'role': 'table_caption'})  # the quote is in a table's caption
    elif kind == 'boundary':
        ranges.append({'start': at, 'end': end, 'role': 'method_qualifier'})  # a condition the text states itself
    elif condition:
        ranges += _found_in(text, (at, end), condition, 'method_qualifier')
    return ranges


def table_at(text, at):
    """The markdown table the line at code point `at` is a row of: {line, header, caption}, each a (start, end) span
    of text or None (a header is the first row when a separator row follows it; the caption is _tables'); None when
    that line is no table row."""
    lines, i, table = _table_of(text, at)
    if table is None:
        return None
    first = table['first']
    header = lines[first] if first < i and SEPARATOR.fullmatch(text[slice(*lines[first + 1])]) else None
    caption = lines[table['caption']] if table['caption'] is not None else None
    return {'line': lines[i], 'header': header, 'caption': caption}


def cell_of(text, at):
    """{row, col} of the table cell at code point `at`: rows from 0 with the header row 0 and the separator row not
    counted, columns from 0; {} when no cell of a table row holds it."""
    lines, i, table = _table_of(text, at)
    col = next((n for n, (s, e) in enumerate(_cells(text, lines[i])) if s <= at <= e), None) if table else None
    if col is None:
        return {}
    rows = [n for n in range(table['first'], i + 1) if not SEPARATOR.fullmatch(text[slice(*lines[n])])]
    return {'row': len(rows) - 1, 'col': col}


def tables(text):
    """The markdown tables of a page's text, in order, each as table_of gives it, for sentence_check.py."""
    lines = _lines(text)
    return [_table(text, lines, t, None) for t in _tables(text, lines)]


def table_of(text, at):
    """The markdown table the line at code point `at` is a row of: {caption, header, rows, row}, as (start, end) spans
    of text: its caption line or None, the cells of its header row or [] (a header is the first row when a separator
    row follows it), the cells of each row after the header, and the number in rows of the line at `at` (None for the
    header); None when that line is no table row."""
    lines, i, table = _table_of(text, at)
    return _table(text, lines, table, i) if table else None


def _table(text, lines, table, i):
    first, last = table['first'], table['last']
    headed = first < last and SEPARATOR.fullmatch(text[slice(*lines[first + 1])])
    body = [n for n in range(first + 1 if headed else first, last + 1) if not SEPARATOR.fullmatch(text[slice(*lines[n])])]
    return {'caption': lines[table['caption']] if table['caption'] is not None else None,
            'header': _cells(text, lines[first]) if headed else [], 'rows': [_cells(text, lines[n]) for n in body],
            'row': body.index(i) if i in body else None}


def _table_of(text, at):
    """(lines of text, the number of the line at code point `at`, the table of _tables it is a row of or None)."""
    lines = _lines(text)
    i = next(n for n, (s, e) in enumerate(lines) if s <= at <= e)
    return lines, i, next((t for t in _tables(text, lines) if t['first'] <= i <= t['last']), None)


def _tables(text, lines):
    """The markdown tables of a page's text, in order: {first, last, caption}, the numbers of its first and last row
    line and of its caption line or None. A caption is the first line above or below a table that is not blank, when
    it begins as a caption does. A page puts its captions on one side of its tables: the side of the first caption
    only one table can have (one between two tables could be either's), above when there is none. A table without a
    caption on that side takes one on the other side that no other table can have."""
    blocks, n = [], 0
    while n < len(lines):
        if _is_row(text, lines[n]):
            first = n
            while n + 1 < len(lines) and _is_row(text, lines[n + 1]):
                n += 1
            blocks.append((first, n))
        n += 1

    def caption(at, step):
        while 0 <= at < len(lines) and not text[slice(*lines[at])].strip():
            at += step
        return at if 0 <= at < len(lines) and CAPTION.match(text[slice(*lines[at])]) else None

    sides = [(caption(first - 1, -1), caption(last + 1, 1)) for first, last in blocks]
    shared = {above for above, _below in sides} & {below for _above, below in sides} - {None}
    side = next((n for pair in sides for n, line in enumerate(pair) if line is not None and line not in shared), 0)
    return [{'first': first, 'last': last,
             'caption': pair[side] if pair[side] is not None else
             pair[1 - side] if pair[1 - side] not in shared else None}
            for (first, last), pair in zip(blocks, sides)]


def _in_table(text, at, table):
    """Whether the quote at `at` is in the table the evidence names (by its caption)."""
    caption = (table_at(text, at) or {}).get('caption')
    return caption is not None and _names(text, caption, table)


def _lines(text):
    spans, start = [], 0
    for line in text.split('\n'):
        spans.append((start, start + len(line)))
        start += len(line) + 1
    return spans


def _line(text, at):
    return next(span for span in _lines(text) if span[0] <= at <= span[1])


def _is_row(text, span):
    return text[slice(*span)].lstrip().startswith('|')


def _cells(text, span):
    """(start, end) of the text of each cell of a table row line, without the spaces around it; a row may leave out
    its closing bar."""
    start, end = span
    bars = [n for n in range(start, end) if text[n] == '|']
    if not text[start:end].rstrip().endswith('|'):
        bars.append(end)
    cells = []
    for left, right in zip(bars, bars[1:]):
        first, last = left + 1, right
        while first < last and text[first].isspace():
            first += 1
        while last > first and text[last - 1].isspace():
            last -= 1
        cells.append((first, last))
    return cells


def _row_name(text, at):
    table = table_at(text, at)
    if not table:
        return None
    cells = _cells(text, table['line'])
    return _said(text, cells[0]) if cells else None


def _names(text, span, table):
    """Whether the caption at span names the table (Table 3 and not Table 30)."""
    caption = text[slice(*span)].strip()
    name = _plain(table)
    return caption.startswith(name) and not caption[len(name):len(name) + 1].isdigit()


def _found_in(text, span, words, role):
    at = text.find(words, span[0], span[1])
    return [{'start': at, 'end': at + len(words), 'role': role}] if at >= 0 else []


def _said(text, span):
    return _plain(text[slice(*span)])


def _plain(value):
    return ' '.join(str(value or '').split())
