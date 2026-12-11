"""Checking one sentence against the paper's text a project holds: each value the sentence states, where it stands in
the text and what the text says around it (a table's caption, row and column, or the sentence it stands in), beside
what the sentence names. paper_reading.py answers memo.check_sentence with it, for an Agent (developer_api.py), and
companion.py answers connector.check_sentence, for a sentence a reader selected in one version of an answer in the
Obsidian or Zotero companion, with the excerpts that sentence cites. Nothing is written. The excerpts are the evidence
index's, each material read while its files keep the hash it was indexed with (entry_evidence.py's reading, pages and
tables).

The caller gives the materials in the order they are read: the materials of the excerpts the sentence cites, then the
paper's text in the project, cleaned before original, so that a value the cited excerpts or a card left out is read in
the paper's own table. The first material that has a value gives its places. Several places are narrowed, each step
only when it leaves some: to those in a cited excerpt, in a row the sentence names, in a column it names, then those
under a caption that has none of the sentence's words another caption on the page has. One place is left, or
candidates.

Words are compared, never meanings: there is no verdict on the sentence. A row is named when the sentence has its
header, a column when it has its header or the words of it no other column of the table has (top-1 of 'top-1 err.'),
a table when the sentence has its label (Table 3, 表 3). A word of the sentence that the caption of another table on
the page has, and the place's own caption, headers and cell do not, is that table's condition: 10-crop is Table 3's,
not that of Table 4 where 19.38 stands. A value found nowhere may be the difference of two cells of one table, in two
rows or two columns the sentence names: it is given as derived, with both cells, the larger first, and their unit.
"""
from __future__ import annotations

import re
from decimal import Decimal

from memorive.documents.processing.chinese_structure import HAN
from memorive.research.workspace.answer_evidence import CITATION_MARK
from memorive.research.workspace.entry_evidence import EntryEvidence, occurrences, page_text, pages, table_of, tables
from memorive.research.workspace.evidence import checking_each_file_once

# The values a sentence states, read as the memo-research Skill's drafts.stated_values reads them (its scripts run
# without this package): a whole number up to ten is a count or an ordinal, and a number in a name (ResNet-152, top-1,
# 10-crop, mAP@.5), a page or a place in the paper is no value, nor is a year.
NUMBER = re.compile(r'(?<![\d.])\d+(?:,\d{3})*(?:\.\d+)?')
NAME = re.compile(r'(?<![A-Za-z0-9_.])(?:[0-9][A-Za-z0-9_.+/-]*[A-Za-z]|[A-Za-z])[A-Za-z0-9_.+/-]*'
                  r'(?:@(?:\[[^\]\n]*\]|[A-Za-z0-9_.]+))?')
PAGE_REFERENCE = re.compile(r'(?:\bpp?\.|\bpages?|第|页)\s*\d+(?:\s*[-–]\s*\d+)?|\d+(?:\s*[-–]\s*\d+)?\s*页')
PLACE_REFERENCE = re.compile(
    r'§+\s*\d+(?:\.\d+)*'
    r'|\b(?:sections?|sec|tables?|tab|figures?|fig|equations?|eq|appendix)\.?\s*\(?\d+(?:\.\d+)*\)?'
    r'|第\s*\d+(?:\.\d+)*\s*[节章表图]|\d+(?:\.\d+)*\s*[节章]'
    r'|(?:^|(?<=[\s(（,，.。;；:：见如在由从据及与和]))[表图]\s*\d+(?:\.\d+)*', re.I)
LABEL = re.compile(r'(?<![A-Za-z])(?:Table|Tab\.|表)\s*(S?\d+(?:\.\d+)*[A-Za-z]?)(?![A-Za-z0-9])', re.I)
# What a header or a cell says, without the marks of a citation or a footnote ('VGG [40]', '8.43<sup>†</sup>').
MARKS = re.compile(r'\[\d+(?:\s*[,–-]\s*\d+)*\]|<su[bp]\b[^>]*>.*?</su[bp]\s*>|[†‡*]')
CELL_NUMBER = re.compile(r'[-+−]?\d+(?:,\d{3})*(?:\.\d+)?')
WORD = re.compile(rf'[A-Za-z0-9][A-Za-z0-9_.+/@-]*|[{HAN}]+')
HAN_WORD = re.compile(f'[{HAN}]+')
HEADED = re.compile(f'[A-Za-z0-9{HAN}]')
# Words too common to tell two captions apart.
COMMON = frozenset('a an and are as at be by fig figure for from in is it its of on or tab table than that the their '
                   'these this to was were when where which with'.split())
# Mask the unit before names so a value such as 21.43s remains a number.
UNIT = r'(?:([%％]|per ?cent(?:age points?)?|个百分点)|(seconds?|secs?|s|秒))'
UNIT_SUFFIX = re.compile(r'(?<=\d)\s*' + UNIT + r'(?![A-Za-z])', re.I)
HEADER_UNIT = re.compile(r'\s*\(\s*' + UNIT + r'\s*\)\s*$', re.I)
SENTENCE_END = re.compile(r'(?<=[.!?])\s+(?=\S)|(?<=[。！？；;])|\n\s*\n')


def stated(sentence):
    """The values a sentence states, in order and once each: {value as written, unit ('%', 's' or None)}."""
    text = re.sub(CITATION_MARK, ' ', sentence)
    units = {m.start(): '%' if m.group(1) else 's' for m in UNIT_SUFFIX.finditer(text)}
    for pattern in (UNIT_SUFFIX, PAGE_REFERENCE, PLACE_REFERENCE, NAME):
        text = pattern.sub(lambda m: ' ' * len(m.group()), text)
    found = {}
    for match in NUMBER.finditer(text):
        written, unit = match.group(), units.get(match.end())
        number = Decimal(written.replace(',', ''))
        if ('.' in written or number > 10 or unit) and not (
                number == number.to_integral() and 1900 <= number <= 2100):
            found.setdefault((written, unit), {'value': written, 'unit': unit})
    return list(found.values())


def labels(text):
    """The numbers of the tables a text names (3 of 'Table 3' and of '表 3'), in upper case."""
    return {m.group(1).upper() for m in LABEL.finditer(text)}


def table_label(text, table):
    caption = table['caption']
    match = caption and LABEL.match(text[slice(*caption)].strip())
    return match.group(1).upper() if match else None


def named_tables(said, text):
    asked = labels(said)
    return (t for t in tables(text) if not asked or table_label(text, t) in asked)


def terms(text):
    """The words a sentence and a caption are compared by: words of Latin letters or digits that have a letter, in
    lower case, a plural without its s (PMIDs as pmid), and each pair of Han characters."""
    found = set()
    for word in WORD.findall(text):
        if HAN_WORD.match(word):
            found.update(word[n:n + 2] for n in range(len(word) - 1))
            continue
        word = word.lower().strip('.-+/@')
        if len(word) > 3 and word.endswith('s') and word[-2].isalpha():
            word = word[:-1]
        if any(c.isalpha() for c in word) and word not in COMMON:
            found.add(word)
    return found


def names(sentence, label):
    """Whether the sentence has a header as words of its own: ResNet-152 is not ResNet-15. A header of marks alone ('-')
    names nothing."""
    label = clean(label)
    return bool(HEADED.search(label)) and re.search(r'(?<![A-Za-z0-9])' + r'\s+'.join(map(re.escape, label.split()))
                                     + r'(?![A-Za-z0-9])', sentence, re.I) is not None


def clean(said):
    return ' '.join(MARKS.sub(' ', said or '').split())


class SentenceCheck:
    def __init__(self, index):
        self.index = index  # evidence.EvidenceIndex
        self.reader = EntryEvidence(index)

    def check(self, project, sentence, cited, materials):
        """{values, read_scope: {materials read}}: each value the sentence states, with its status, its places, the
        cells at the rows and columns the sentence names and what it may be derived from. cited: the ids of the
        excerpts the sentence cites; materials: the text to read them in, in order."""
        said = re.sub(CITATION_MARK, ' ', sentence)
        read, runs = [], {}

        def text_of(material):
            """[(run, text)] of a material's pages; None when it cannot be read now."""
            if material['id'] not in runs:
                try:
                    rows = self.reader.excerpts(project, material)
                except (OSError, ValueError):  # the file changed or cannot be read now
                    runs[material['id']] = None
                else:
                    read.append(material['id'])
                    runs[material['id']] = [(run, page_text(run)) for run in pages(rows)]
            return runs[material['id']]

        values = []
        with checking_each_file_once():
            for value in stated(said):
                values.append(self._value(said, value, set(cited), materials, text_of))
        return {'values': values, 'read_scope': {'materials': read}}

    def _value(self, said, value, cited, materials, text_of):
        found, at = [], None
        for material in materials:
            texts = text_of(material) or []
            found = [(run, text, span) for run, text in texts for span in occurrences(text, value['value'])]
            if found:
                at = material, texts
                break
        if not any(text_of(m) is not None for m in materials):  # no text of the paper could be read
            return dict(value, status='not_read', places=[], derived=[], named_cells=[])
        if not found:  # what the rows and columns the sentence names hold, in the first text with such a row
            at = next(((m, text_of(m)) for m in materials if any(self._named(said, text, t)[0]
                       for _run, text in text_of(m) or [] for t in named_tables(said, text))), None)
            derived = self._derived(said, value, at) if at else []
            return dict(value, status='derived' if derived else 'not_found', places=[], derived=derived,
                        named_cells=self._cells(said, at, None) if at else [])
        places = [self._place(said, value['unit'], at[0], run, text, span, cited) for run, text, span in found]
        for keep in (lambda p: p['cited'], lambda p: p['_row'] == 'named', lambda p: p['_column'] == 'named',
                     lambda p: 'table' not in p['mismatch'], lambda p: 'unit' not in p['mismatch'],
                     lambda p: 'unit' not in p['missing']):
            if len(places) > 1:
                places = [p for p in places if keep(p)] or places
        if len(places) > 1:
            status = 'candidates'
        elif places[0]['mismatch']:
            status = 'mismatch'
        elif (places[0]['_row'] == 'named' and (places[0]['_column'] == 'named' or places[0]['_columns'] == 1)
              and 'unit' not in places[0]['missing']):
            status = 'matches'
        else:
            status = 'located'
        cells = [] if status == 'matches' else self._cells(said, at, places[0] if len(places) == 1 else None)
        return dict(value, status=status, places=[{k: v for k, v in p.items() if not k.startswith('_')} for p in places],
                    derived=[], named_cells=cells)

    def _place(self, said, unit, material, run, text, span, cited):
        """One place of a value at span (start, end) of a page's text, in the excerpt that holds it."""
        start, end = span
        row, offset = next((r, o) for r, o in reversed(run) if o <= start)
        table = table_of(text, start)
        cells = table['rows'][table['row']] if table and table['row'] is not None else []
        col = next((n for n, (s, e) in enumerate(cells) if s <= start and end <= e), None)
        ranges = [(start, end, 'value')]
        place = {'evidence_id': row['id'], 'artifact_id': material['id'], 'content_hash': material['content_hash'],
                 'page': row['page'], 'cited': row['id'] in cited, 'text': row['text'], 'offset_unit': 'unicode_code_point'}
        if not col:  # out of a table, or a row's own name: the sentence of the text it is in
            ends = list(SENTENCE_END.finditer(text))
            ranges.append((max(b for b in (0, *(m.end() for m in ends)) if b <= start),
                           min(b for b in (*(m.start() for m in ends), len(text)) if b >= end), 'sentence'))
            missing = ['page'] * (row['page'] is None) + ['table'] * bool(labels(said))
            place.update(table=None, row=None, column=None, row_cells=[], mismatch=[], other_tables=[],
                         missing=missing, _row='unnamed', _column='unnamed', _columns=0)
        else:
            header, caption = table['header'], table['caption']
            rows, columns = self._named(said, text, table)
            own, asked = table_label(text, table), labels(said)
            others = self._other_tables(said, text, table, (table['row'], col))
            source_unit = self._unit(text, table, table['row'], col)
            # A parenthesized qualifier may also name a condition, for instance "score (baseline)".
            comparable_unit = source_unit in ('%', 's')
            state = lambda n, named: 'named' if n in named else 'other' if named else 'unnamed'
            place.update(table=text[slice(*caption)] if caption else None, row=clean(text[slice(*cells[0])]),
                         column=clean(text[slice(*header[col])]) if col < len(header) else None,
                         row_cells=[{'column': clean(text[slice(*header[n])]) if n < len(header) else None,
                                     'value': clean(text[slice(*cells[n])])} for n in range(1, len(cells))],
                         mismatch=[name for name, wrong in (('table', asked and own and own not in asked or others),
                                                            ('row', state(table['row'], rows) == 'other'),
                                                            ('column', state(col, columns) == 'other'),
                                                            ('unit', unit and comparable_unit and unit != source_unit)) if wrong],
                         other_tables=others, missing=['page'] * (row['page'] is None) + ['table'] * (caption is None)
                         + ['unit'] * bool(unit and not comparable_unit),
                         _row=state(table['row'], rows), _column=state(col, columns), _columns=len(cells) - 1)
            # A cell past the last heading (a row with more cells than its table has headings) has no column header.
            ranges += [(*cells[0], 'row_header')] + [(*h, 'column_header') for h in header[col:col + 1]]
            ranges += [(*caption, 'table_caption')] if caption else []
        local = [{'start': max(s, offset) - offset, 'end': min(e, offset + len(row['text'])) - offset, 'role': role}
                 for s, e, role in ranges if max(s, offset) < min(e, offset + len(row['text']))]
        return dict(place, ranges=local)

    @staticmethod
    def _other_tables(said, text, table, *positions):
        caption, header = table['caption'], table['header']
        spans = [caption] if caption else []
        for r, c in positions:
            row = table['rows'][r]
            spans.extend((row[0], row[c], *header[c:c + 1]))
        unmatched = terms(said) - terms(' '.join(text[slice(*s)] for s in spans))
        return [{'table': text[slice(*t['caption'])], 'terms': sorted(words)} for t in tables(text)
                if t['caption'] and t['caption'] != caption
                for words in [unmatched & terms(text[slice(*t['caption'])])] if words]

    def _named(self, said, text, table):
        """(rows, columns) of a table the sentence names: the numbers in rows (a header named inside a longer one
        named is not: ResNet-34 of ResNet-34 B), and of columns after the first."""
        heads = {n: clean(text[slice(*cells[0])]) for n, cells in enumerate(table['rows']) if cells}
        rows = {n for n, head in heads.items() if names(said, head)}
        rows = {n for n in rows if not any(m != n and len(heads[m]) > len(heads[n])
                                           and heads[n].lower() in heads[m].lower() for m in rows)}
        header = [HEADER_UNIT.sub('', clean(text[slice(*h)])) for h in table['header']]
        words = [set(h.split()) for h in header[1:]]
        shared = set.intersection(*words) if words else set()
        columns = {n for n, h in enumerate(header) if n and (names(said, h) or (
            set(h.split()) - shared and all(names(said, w.strip(',;:')) for w in set(h.split()) - shared)))}
        return rows, columns

    def _cells(self, said, at, place):
        """The cells at the rows and columns the sentence names, in each table of the pages of the text at (material,
        [(run, text)]), but the place itself: a column the sentence does not name is the place's (by its header);
        a table where the sentence names no row has none."""
        if at is None:
            return []
        material, texts = at
        found = []
        for run, text in texts or []:
            for table in named_tables(said, text):
                rows, columns = self._named(said, text, table)
                header = [clean(text[slice(*h)]) for h in table['header']]
                if not columns and place and place['column'] in header[1:]:
                    columns = {header.index(place['column'], 1)}
                for r in sorted(rows):
                    cells = table['rows'][r]
                    for c in sorted(columns):
                        if c >= len(cells) or place and place['row'] == clean(text[slice(*cells[0])]) and (
                                place['column'] == header[c] and place['table'] == (table['caption'] and text[slice(*table['caption'])])):
                            continue
                        found.append(self._cell(said, material, run, text, table, r, c))
        return found

    def _cell(self, said, material, run, text, table, r, c):
        cells, header, caption = table['rows'][r], table['header'], table['caption']
        at = cells[c][0]
        row, _offset = next((x, o) for x, o in reversed(run) if o <= at)
        heads = ' '.join(text[slice(*s)] for s in (cells[0], *header[c:c + 1]))
        return {'evidence_id': row['id'], 'artifact_id': material['id'], 'content_hash': material['content_hash'],
                'page': row['page'], 'table': text[slice(*caption)] if caption else None, 'row': clean(text[slice(*cells[0])]),
                'column': clean(text[slice(*header[c])]) if c < len(header) else None,
                'value': clean(text[slice(*cells[c])]),
                'conditions': sorted(terms(said) & terms(text[slice(*caption)]) - terms(heads)) if caption else []}

    def _derived(self, said, value, at):
        """The pairs of cells of one table whose difference is the value at its own places of decimals: in two rows the
        sentence names, under a column it names (under any column when it names none), or in one such row under two
        columns it names. {operation, inputs (the larger first), unit}."""
        material, texts = at
        wanted = Decimal(value['value'].replace(',', ''))
        step = Decimal(1).scaleb(wanted.as_tuple().exponent)
        found = []
        for run, text in texts or []:
            for table in named_tables(said, text):
                rows, columns = (sorted(part) for part in self._named(said, text, table))
                width = max(map(len, table['rows']), default=0)
                pairs = [((a, c), (b, c)) for c in columns or range(1, width) for a in rows for b in rows if a < b]
                pairs += [((r, a), (r, b)) for r in rows for a in columns for b in columns if a < b]
                for one, two in pairs:
                    numbers = [self._number(text, table, *cell) for cell in (one, two)]
                    if None in numbers or abs(numbers[0] - numbers[1]).quantize(step) != wanted:
                        continue
                    units = [self._unit(text, table, *cell) for cell in (one, two)]
                    if (units[0] != units[1] or value['unit'] and units[0] != value['unit']
                            or self._other_tables(said, text, table, one, two)):
                        continue
                    larger, smaller = (one, two) if numbers[0] >= numbers[1] else (two, one)
                    inputs = [self._cell(said, material, run, text, table, *cell) for cell in (larger, smaller)]
                    found.append({'operation': 'difference', 'inputs': inputs, 'unit': units[0]})
        return found

    def _number(self, text, table, r, c):
        cells = table['rows'][r]
        said = clean(text[slice(*cells[c])]).rstrip('%％').strip() if c < len(cells) else ''
        return Decimal(said.replace(',', '').replace('−', '-')) if CELL_NUMBER.fullmatch(said) else None

    @staticmethod
    def _unit(text, table, r, c):
        """The cell's explicit unit, then its column's, then a percentage in the caption."""
        cell = clean(text[slice(*table['rows'][r][c])])
        match = UNIT_SUFFIX.search(cell)
        if match:
            return '%' if match.group(1) else 's'
        if c < len(table['header']):
            heading = clean(text[slice(*table['header'][c])])
            match = HEADER_UNIT.search(heading)
            if match:
                return '%' if match.group(1) else 's'
            bracket = re.search(r'\(([^()]+)\)\s*$', heading)
            if bracket:
                return bracket.group(1).strip()
            if '%' in heading or '％' in heading:
                return '%'
        caption = text[slice(*table['caption'])] if table['caption'] else ''
        return '%' if '%' in caption or '％' in caption else None
