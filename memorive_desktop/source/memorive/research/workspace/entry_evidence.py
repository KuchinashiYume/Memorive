"""Where an anchor of a card version's entry stands in the paper's text a project holds: the entry locations of
the data contract (4.1), for memo.read_entry_evidence (paper_reading.py) and the window's research page.

Only the project's own materials of the paper are read, its cleaned text first, then its original conversion, each
while its files keep the hash they were indexed with (evidence.py's read; a material that cannot be read now is a
place of status source_unavailable). The anchor's quote is looked up in the text of each page, its excerpts one after
the other: an excerpt ends after 1800 characters, and a long page's table may go on in the next excerpt, under the
header and caption of the one before. A quote that begins or ends with a digit is not found inside a longer number.
Several places are narrowed by what the card version's evidence for the anchor says: its row, then its table, then
its page. What is left is one place, or candidates. A place whose ranges stand in two excerpts is given as one
location in each, with the same status and missing, the quote's first; one without the quote holds the header or
caption.

A place in a table is located as far as the text shows it: the row header, the header of the value's column, the
table's caption above the table and the condition in that caption. A condition elsewhere in the excerpt, such as
another table's caption on the same page, is no condition of this row. Ranges count code points of the excerpt's
text, end not included, and the text is given as it is, with its spaces, line ends and normal form. A material
with a page layout gives the layout block the quote is in.
"""
from __future__ import annotations

import re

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
                        rows = self._excerpts(project, material)
                    except (OSError, ValueError):  # the file changed or cannot be read now
                        unavailable.append(dict(base, evidence_id=None, text=None, page=None,
                                                offset_unit='unicode_code_point', ranges=[],
                                                status='source_unavailable', missing=[]))
                        continue
                    read.append(material['id'])
                    texts = [(run, page_text(run)) for run in pages(rows)]
                    found = narrowed([(run, text, at) for run, text in texts for at in occurrences(text, quote)], held)
                    if found:
                        return [dict(base, **part) for run, text, at in found
                                for part in self._place(project, material, run, text, at, quote, held, entry['kind'],
                                                        unique=len(found) == 1)], read
        return unavailable, read

    def _excerpts(self, project, material):
        """The excerpts of a material (not its card fields), once its files are checked unchanged."""
        with self.index.store.read() as db:
            rows = [dict(r) for r in db.execute(
                "SELECT id,text,page,line_start,line_end FROM chunks WHERE artifact_id=? AND project=? AND id NOT LIKE 'evf_%' "
                "ORDER BY page,line_start,id", (material['id'], project))]
            if rows:  # every excerpt of a material rests on the same files: reading one checks them
                self.index.read(rows[0]['id'], project, db=db)
        return rows

    def _place(self, project, material, run, text, at, quote, held, kind, *, unique):
        """The locations of one place of the quote at code point `at` of a page's text (run: its excerpts), with its
        ranges, status and what is missing: in a table, the row and column header of a value (row_name, col_name)
        and a table other than the card's (table); anywhere, the condition the evidence or a key number needs
        (condition). One location for each excerpt the ranges stand in."""
        ranges = place_ranges(text, at, quote, held, kind)
        located = {r['role'] for r in ranges}
        table = table_at(text, at)
        missing = []
        if table and (kind == 'key_data' or 'value_cell' in located):
            missing += [name for name, role in (('row_name', 'row_header'), ('col_name', 'column_header'))
                        if role not in located]
        if (kind == 'key_data' or held.get('condition')) and not {'table_caption', 'method_qualifier'} & located:
            missing.append('condition')
        if table and held.get('table') and table['caption'] and not _in_table(text, at, held['table']):
            missing.append('table')
        if not unique or 'table' in missing:
            status = 'candidate'
        elif table and not missing and {'row_header', 'column_header'} <= located:
            status = 'table_cell_located'
        elif 'condition' in missing:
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
    text)] for excerpts of one page whose lines follow on."""
    runs = []
    for row in rows:
        last = runs[-1][-1][0] if runs else None
        if last is not None and last['page'] == row['page'] and last['line_end'] + 1 == row['line_start']:
            runs[-1].append((row, runs[-1][-1][1] + len(last['text']) + 1))
        else:
            runs.append([(row, 0)])
    return runs


def page_text(run):
    return '\n'.join(row['text'] for row, _offset in run)


def occurrences(text, quote):
    """Where the quote begins in text; one that begins or ends with a digit is not taken inside a longer number."""
    found, at = [], text.find(quote)
    while at >= 0:
        end = at + len(quote)
        if not (quote[0].isdigit() and _number_goes_on(text, at - 1, -1)) and not (
                quote[-1].isdigit() and _number_goes_on(text, end, 1)):
            found.append(at)
        at = text.find(quote, at + 1)
    return found


def _number_goes_on(text, i, step):
    """Whether a number goes on at text[i], i - 1 before it (step -1) or i after it (step 1): a digit there, or a
    point or comma and a digit."""
    if not 0 <= i < len(text):
        return False
    j = i + step
    return text[i].isdigit() or (text[i] in '.,' and 0 <= j < len(text) and text[j].isdigit())


def narrowed(found, held):
    """The places (run, text, at) of a quote the card version's evidence picks out: those in its row, then those in
    its table, then those on its page, each only when the evidence names it and some place has it."""
    for name, keep in (('row_name', lambda run, text, at: _row_name(text, at) == _plain(held['row_name'])),
                       ('table', lambda run, text, at: _in_table(text, at, held['table'])),
                       ('page', lambda run, text, at: run[0][0]['page'] == held['page'])):
        if len(found) > 1 and held.get(name) is not None:
            found = [place for place in found if keep(*place)] or found
    return found


def place_ranges(text, at, quote, held, kind):
    """The ranges of one place: the quote; the ranges of the version's evidence inside its quote (a value cell, a row
    header), moved with it; and what the text shows around it. In a table: the value cell when the quote is one,
    the row header the evidence names, the header of the value's column (the one the evidence names, when it names
    one) and the evidence's condition in the table's caption. Out of a table: a table caption the quote is in, a
    boundary condition the quote states, or the evidence's condition inside the quote."""
    end = at + len(quote)
    ranges = [{'start': at, 'end': end, 'role': 'quote'}]
    of_quote = next((r for r in held.get('ranges') or [] if r['role'] == 'quote'), None)
    if of_quote and of_quote['end'] - of_quote['start'] == len(quote):
        ranges += [{'start': at + r['start'] - of_quote['start'], 'end': at + r['end'] - of_quote['start'],
                    'role': r['role']} for r in held['ranges']
                   if r['role'] != 'quote' and of_quote['start'] <= r['start'] and r['end'] <= of_quote['end']]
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
    line = _line(text, at)
    if CAPTION.match(text[slice(*line)]) and _table_follows(text, line[1]):
        ranges.append({'start': at, 'end': end, 'role': 'table_caption'})  # the quote is in a table's caption
    elif kind == 'boundary':
        ranges.append({'start': at, 'end': end, 'role': 'method_qualifier'})  # a condition the text states itself
    elif condition:
        ranges += _found_in(text, (at, end), condition, 'method_qualifier')
    return ranges


def table_at(text, at):
    """The markdown table the line at code point `at` is a row of: {line, header, caption}, each a (start, end) span
    of text or None (a header is the first row when a separator row follows it; a caption is the first line above
    the table that is not blank, when it begins as a caption does); None when that line is no table row."""
    lines = _lines(text)
    i = next(n for n, (s, e) in enumerate(lines) if s <= at <= e)
    if not _is_row(text, lines[i]):
        return None
    first = i
    while first > 0 and _is_row(text, lines[first - 1]):
        first -= 1
    header = lines[first] if first < i and SEPARATOR.fullmatch(text[slice(*lines[first + 1])]) else None
    above = first - 1
    while above >= 0 and not text[slice(*lines[above])].strip():
        above -= 1
    caption = lines[above] if above >= 0 and CAPTION.match(text[slice(*lines[above])]) else None
    return {'line': lines[i], 'header': header, 'caption': caption}


def cell_of(text, at):
    """{row, col} of the table cell at code point `at`: rows from 0 with the header row 0 and the separator row not
    counted, columns from 0."""
    lines = _lines(text)
    i = next(n for n, (s, e) in enumerate(lines) if s <= at <= e)
    first = i
    while first > 0 and _is_row(text, lines[first - 1]):
        first -= 1
    rows = [n for n in range(first, i + 1) if not SEPARATOR.fullmatch(text[slice(*lines[n])])]
    col = next(n for n, (s, e) in enumerate(_cells(text, lines[i])) if s <= at <= e)
    return {'row': len(rows) - 1, 'col': col}


def _in_table(text, at, table):
    """Whether the quote at `at` is in the table the evidence names (by the caption above it)."""
    caption = (table_at(text, at) or {}).get('caption')
    return caption is not None and _names(text, caption, table)


def _table_follows(text, end):
    """Whether the first line after end that is not blank is a table row."""
    for span in _lines(text):
        if span[0] > end and text[slice(*span)].strip():
            return _is_row(text, span)
    return False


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
