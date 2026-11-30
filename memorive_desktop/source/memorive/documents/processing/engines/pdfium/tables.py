"""Finds tables among a page's lines and writes them as Markdown, one row per line.

Two kinds: ruled tables, between three or more horizontal rules of the same width, and tables without rules,
which show as neighbouring lines whose cells, mostly numbers, stand in the same columns.
"""
from __future__ import annotations

from bisect import bisect
import collections
from dataclasses import dataclass
import re
import statistics

from memorive.platform.pdf.characters import SOFT_HYPHEN

CAPTION = re.compile(r'^(?:fig(?:ure|\.)?|table|tab(?:elle|\.)|abb(?:ildung|\.)|scheme|box|图|表|図)\s*(?:\d|[IVX]+\b)', re.I)
_NUMERIC = re.compile(r'^[<>~≈±+\-−–(]*\d[\d.,×x/%±*†‡()−–\-+]*[a-zA-Z%°†‡*]{0,4}$|^[-–−]$|^n\.?[da]\.?$')


@dataclass
class Table:
    words: list
    ruled: bool = False
    header: tuple = ()
    breaks: tuple = ()
    rules: tuple = ()


def find_tables(page):
    tables = _ruled_tables(page)
    taken = {id(word) for table in tables for word in table.words}
    line_at = {id(w): i for i, line in enumerate(page.lines) for w in line.words}
    for gap in (.47, .42):      # first by gaps that are surely no word spaces, then for tables set closer
        for words in _aligned_tables(page.lines, taken, gap):
            if any(id(w) in taken for w in words):
                continue
            table = _wrapped_table(page.lines, words, line_at, taken) or Table(words)
            tables.append(table)
            taken.update(id(w) for w in table.words)
    return tables


def _gutters(words, size):
    """Centres of vertical strips left blank across all supplied words."""
    spans = sorted((w.x0, w.x1) for w in words)
    right = spans[0][1]
    gaps = []
    for left, end in spans[1:]:
        if left - right >= max(3.2, size):
            gaps.append((left + right) / 2)
        right = max(right, end)
    return tuple(gaps)


def _wrapped_table(lines, seed, line_at, taken):
    """Recover a captioned grid split by a wrapped label in PDF reading order."""
    first, last = line_at[id(seed[0])], line_at[id(seed[-1])]
    size = lines[first].size
    before = first - 1
    while before >= 0 and 0 < lines[before].base - lines[first].base < 12 * size:
        if CAPTION.match(lines[before].text):
            break
        before -= 1
    if before < 0 or not (CAPTION.match(lines[before].text) and re.match(r'(?:tab|表)', lines[before].text, re.I)):
        return None
    header = tuple(w for line in lines[before + 1:first] for w in line.words)
    if not header or not 0 < lines[before].base - lines[first].base < 12 * size:
        return None
    breaks = _gutters(seed, size)
    if len(breaks) < 2:
        return None
    # A narrow label can precede the rest of its row in reading order, even
    # when the following numeric cells are physically one baseline higher.
    words = list(seed)
    label_seen = False
    data_end = len(words)
    previous = lines[last].base
    for line in lines[last + 1:]:
        if (not -2 * size < previous - line.base < 3.6 * size or CAPTION.match(line.text)
                or any(id(w) in taken for w in line.words)):
            break
        if line.x1 < breaks[0]:
            label_seen = True
        elif (line.x1 < breaks[1] or sum(bool(_NUMERIC.match(w.text)) for w in line.words) < 2
              or any(w.x0 < cut < w.x1 for w in line.words for cut in breaks)):
            break
        else:
            data_end = len(words) + len(line.words)
        words.extend(line.words)
        previous = line.base
    if not label_seen or data_end == len(seed) or any(id(w) in taken for w in header):
        return None
    words = [*header, *words[:data_end]]
    final_breaks = _gutters(words, size)
    if len(final_breaks) != len(breaks):
        return None
    headings = {bisect(final_breaks, (w.x0 + w.x1) / 2) for w in header}
    if len(headings) != len(final_breaks) + 1:
        return None
    return Table(words, header=header, breaks=final_breaks)


def _ruled_tables(page):
    """Word groups between the first and the last of three or more rules that share both ends."""
    groups = []
    for y, x0, x1 in page.rules:
        if x1 - x0 < 60:
            continue
        for group in groups:
            if abs(group['x0'] - x0) < 6 and abs(group['x1'] - x1) < 6 and group['ys'][-1] - y < 170:
                group['ys'].append(y)
                break
        else:
            groups.append({'x0': x0, 'x1': x1, 'ys': [y]})
    tables = []
    for group in groups:
        x0, x1 = group['x0'], group['x1']
        captions = [line.base for line in page.lines if CAPTION.match(line.text) and x0 - 60 <= line.x0 <= x1 and line.x1 > x0]
        part = []
        for y in [*group['ys'], None]:
            if y is None or (part and any(y < caption < part[-1] for caption in captions)):
                inside = _words_between(page, x0, x1, part) if len(part) >= 3 else []
                digits = sum(any(ch.isdigit() for ch in w.text) for w in inside)
                if len(inside) >= 6 and digits * 6 >= len(inside):
                    tables.append(Table(inside, ruled=True, rules=tuple(part)))
                part = []
            part.append(y)
    return tables


def _words_between(page, x0, x1, ys):
    return [w for line in page.lines for w in line.words
            if x0 - 4 <= w.x0 and w.x1 <= x1 + 4 and ys[-1] - 2 <= w.middle <= ys[0] + 2]


def _cells(words, gap):
    """Words of one row as cells: a gap wider than a space starts a new one."""
    row = [[words[0]]]
    for word in words[1:]:
        if word.x0 - row[-1][-1].x1 < gap:
            row[-1].append(word)
        else:
            row.append([word])
    return row


def _aligned_tables(lines, taken, gap):
    """Runs of three or more neighbouring lines whose cells, mostly numbers, stand in the same columns. gap: the
    least distance of two cells, in font sizes."""
    tables, run = [], []

    def end_run():
        if len(run) >= 3:
            cells = [cell for _, row in run for cell in row]
            numeric = sum(_is_numeric(cell) for cell in cells)
            columns, rows = collections.Counter(len(row) for _, row in run).most_common(1)[0]
            labels = sum(bool(re.fullmatch(r'\[?\d{1,3}[.\])]', row[0][0].text)) for _, row in run)   # a list, such as references
            if (columns >= 3 and rows * 2 >= len(run) and numeric * 100 >= 38 * len(cells) and labels * 2 < len(run)
                    and _straight(run, columns)):
                tables.append([w for line, _ in run for w in line.words])
        run.clear()

    for line in lines:
        if any(id(w) in taken for w in line.words) or CAPTION.match(line.text):
            end_run()
            continue
        row = _cells(line.words, max(3.2, line.size * gap))
        good = len(row) >= 3 and sum(_is_numeric(cell) for cell in row) >= 2
        if run and not 0 < run[-1][0].base - line.base < 3.6 * line.size:
            end_run()
        inside = run and line.x0 >= min(r[0].x0 for r in run) - 3 and line.x1 <= max(r[0].x1 for r in run) + 3
        if good or (inside and len(row) >= 2):
            run.append((line, row))
        else:
            end_run()
    end_run()
    return tables


def _is_numeric(cell):
    return bool(_NUMERIC.match(''.join(w.text for w in cell)))


def _straight(run, columns):
    """The rows with the usual number of cells line up: each column's cells share a left, right or middle edge."""
    rows = [row for _, row in run if len(row) == columns]
    if len(rows) < 2:
        return False
    for k in range(1, columns):
        edges = [(row[k][0].x0, row[k][-1].x1) for row in rows]
        spread = min(statistics.pstdev([a for a, _ in edges]), statistics.pstdev([b for _, b in edges]),
                     statistics.pstdev([(a + b) / 2 for a, b in edges]))
        if spread > 5:
            return False
    return True


def _label_owner(rows, index, anchors, boundary):
    """Return the adjacent data row for a wrapped label or keep an ambiguous line separate."""
    at = bisect(anchors, index)
    neighbors = anchors[max(0, at - 1):at + 1]
    word = rows[index][0]
    if len(neighbors) == 1:
        near = neighbors[0]
        return near if abs(rows[near][0].base - word.base) <= 1.5 * word.size else index
    if len(neighbors) != 2:
        return index
    above, below = neighbors
    up = rows[above][0].base - word.base
    down = word.base - rows[below][0].base
    if abs(up - down) > .2 * word.size:
        return above if up < down else below

    def would_wrap(first, second):
        # With uniform leading, identify which first line ran out of horizontal space.
        label = [w for w in rows[first] if w.x1 < boundary]
        next_word = rows[second][0]
        return bool(label and next_word.x1 < boundary
                    and label[-1].x1 + next_word.size / 4 + next_word.x1 - next_word.x0 > boundary)

    from_above, to_below = would_wrap(above, index), would_wrap(index, below)
    if from_above == to_below:
        return index
    return above if from_above else below


def _grid_markdown(table, line_of, write):
    """Join multiline labels within their printed cell, including detached note marks."""
    headings = {id(w) for w in table.header}
    def row_text(row):
        cells = [''] * (len(table.breaks) + 1)
        for word in row:
            column = bisect(table.breaks, (word.x0 + word.x1) / 2)
            cells[column] = (cells[column] + ' ' + write(word, line_of[id(word)])).strip()
        return cells

    header_lines = [row_text(row) for row in _rows(table.header, line_of)]
    output = [[' '.join(s for s in column if s) for column in zip(*header_lines)]]
    rows = _rows([w for w in table.words if id(w) not in headings], line_of)
    values = [row_text(row) for row in rows]
    anchors = [i for i, cells in enumerate(values) if any(cells[1:])]
    labels = collections.defaultdict(list)
    for i, cells in enumerate(values):
        owner = i if any(cells[1:]) else _label_owner(rows, i, anchors, table.breaks[0])
        if values[i][0]:
            labels[owner].append(values[i][0])
    for i, cells in enumerate(values):
        if i in labels or any(cells[1:]):
            output.append([' '.join(labels[i]), *cells[1:]])
    rendered = ['| ' + ' | '.join(c.replace('|', '\\|') for c in row) + ' |' for row in output]
    rendered.insert(1, '|' + '---|' * len(output[0]))
    return '\n'.join(rendered).replace(SOFT_HYPHEN, '-')


def table_markdown(table, line_of, write):
    """A Markdown table, or None when no columns show. write(word, line) gives a word's text. The header of a
    table without an identified header stays empty, so a row of values never becomes column names."""
    if table.header:
        return _grid_markdown(table, line_of, write)
    words = table.words
    size = statistics.median(w.size for w in words)
    rows = _rows(words, line_of)
    if len(rows) < 2:
        return None
    cells = [[(cell[0].x0, cell[-1].x1, ' '.join(write(w, line_of[id(w)]) for w in cell))
              for cell in _cells(row, max(3.2, size * .5))] for row in rows]
    columns = _columns(cells)
    if columns is None or sum(len(row) > 1 for row in cells) * 2 < len(cells):   # the legend between a diagram's grid lines
        return None
    out = []
    for row in cells:
        texts = [''] * len(columns)
        for a, b, text in row:
            k = max(range(len(columns)), key=lambda k: min(b, columns[k][1]) - max(a, columns[k][0]))
            texts[k] = (texts[k] + ' ' + text).strip()
        out.append('| ' + ' | '.join(text.replace('|', '\\|') for text in texts) + ' |')
    # Paired rules around a table do not by themselves mark its first measurement as a header.
    divider = any(rows[1][0].base < y < rows[0][0].base for y in table.rules)
    measured = any(re.match(r'[<>~≈±+−-]?\d', text) for _, _, text in cells[0][1:])
    if not table.ruled or (not divider and measured):
        out.insert(0, '|' + '  |' * len(columns))
    out.insert(1, '|' + '---|' * len(columns))
    return '\n'.join(out).replace(SOFT_HYPHEN, '-')


def _rows(words, line_of):
    def base(word):
        line = line_of[id(word)]
        return line.base if word.size < .86 * line.size else word.base

    rows = []
    for word in sorted(words, key=lambda w: -base(w)):
        if rows and abs(base(rows[-1][0]) - base(word)) < max(2.2, .42 * max(rows[-1][0].size, word.size)):
            rows[-1].append(word)
        else:
            rows.append([word])
    for row in rows:
        row.sort(key=lambda w: w.x0)
    return rows


def _columns(cells):
    """Where the columns lie: [[left, right]], or None."""
    # The usual number of cells, not the largest: a row with one value split in two must not add a column.
    counts = collections.Counter(len(row) for row in cells if len(row) >= 2)
    if not counts:
        return None
    usual = max(counts, key=lambda n: (counts[n], n))
    widest = max(counts)
    if counts[widest] >= 2 and counts[widest] * 3 >= counts[usual]:
        usual = widest
    columns = [[a, b] for a, b, _ in max((row for row in cells if len(row) == usual), key=lambda row: row[-1][1] - row[0][0])]
    # Two columns that more rows fill with one cell than with two are one column.
    k = 0
    while k + 1 < len(columns):
        (p, q), (u, v) = columns[k], columns[k + 1]
        across = sum(any(a < q and b > u for a, b, _ in row) for row in cells)
        apart = sum(any(a < q and b > p and b <= u for a, b, _ in row) and any(a < v and b > u and a >= q for a, b, _ in row)
                    for row in cells)
        if across > apart:
            columns[k:k + 2] = [[p, v]]
        else:
            k += 1
    if len(columns) < 2:
        return None
    for _ in range(2):
        for row in cells:
            for a, b, _text in row:
                hit = [k for k, (p, q) in enumerate(columns) if a < q and b > p]
                if len(hit) == 1:
                    k = hit[0]
                    columns[k] = [max(min(a, columns[k][0]), columns[k - 1][1] if k else -1e9),
                                  min(max(b, columns[k][1]), columns[k + 1][0] if k + 1 < len(columns) else 1e9)]
    return columns
