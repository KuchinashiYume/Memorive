"""Finds tables among a page's lines and writes them as Markdown, one row per line.

Two kinds: ruled tables, between three or more horizontal rules of the same width, and tables without rules,
which show as neighbouring lines whose cells, mostly numbers, stand in the same columns.
"""
from __future__ import annotations

import collections
import re
import statistics

from memorive.platform.pdf.characters import SOFT_HYPHEN

CAPTION = re.compile(r'^(?:fig(?:ure|\.)?|table|tab(?:elle|\.)|abb(?:ildung|\.)|scheme|box|图|表|図)\s*(?:\d|[IVX]+\b)', re.I)
_NUMERIC = re.compile(r'^[<>~≈±+\-−–(]*\d[\d.,×x/%±*†‡()−–\-+]*[a-zA-Z%°†‡*]{0,4}$|^[-–−]$|^n\.?[da]\.?$')


def find_tables(page):
    """[(words, whether ruled)] of the page's tables."""
    ruled = _ruled_tables(page)
    taken = {id(word) for words in ruled for word in words}
    plain = []
    for gap in (.47, .42):      # first by gaps that are surely no word spaces, then for tables set closer
        found = _aligned_tables(page.lines, taken, gap)
        plain += found
        taken |= {id(word) for words in found for word in words}
    return [(words, True) for words in ruled] + [(words, False) for words in plain]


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
                    tables.append(inside)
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


def table_markdown(words, line_of, write, ruled):
    """A Markdown table, or None when no columns show. write(word, line) gives a word's text. The header of a
    table without rules stays empty, so that a row of values is never shown as column names."""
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
    if not ruled:
        out.insert(0, '|' + '  |' * len(columns))
    out.insert(1, '|' + '---|' * len(columns))
    return '\n'.join(out).replace(SOFT_HYPHEN, '-')


def _rows(words, line_of):
    def base(word):
        line = line_of[id(word)]
        return line.base if word.size < .86 * line.size else word.base

    rows = []
    for word in sorted(words, key=lambda w: -base(w)):
        if rows and abs(base(rows[-1][0]) - base(word)) < max(2.2, word.size * .42):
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
