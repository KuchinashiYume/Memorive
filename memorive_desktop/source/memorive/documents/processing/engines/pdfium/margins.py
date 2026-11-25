"""Takes out of the pages what stands around the text: running heads, page numbers, line numbers."""
from __future__ import annotations

import collections
import re

from memorive.documents.processing.engines.pdfium.tables import _cells

_PAGE_NUMBER = re.compile(r'[-–\s]*\d{1,4}[-–\s]*')


def take_out(pages) -> bool:
    """Take the margins out of every page; whether line numbers were among them."""
    numbers = [_line_numbers(page.lines) for page in pages]
    beside = [_beside_text(found, page.lines) for found, page in zip(numbers, pages)]
    numbered = sum(beside) * 2 > len(pages)   # a manuscript
    if numbered:
        margin = [_place(found) for found, text in zip(numbers, beside) if text]
        for page, found, text in zip(pages, numbers, beside):
            if text or found and _in_place(found, margin):   # beside no text and elsewhere: the numbers of a table
                page.lines = _without(page.lines, {id(w) for w in found})
    heads = _running_heads(pages)
    for page in pages:
        page.lines = [line for line in page.lines if not _in_margin(line, page, heads)]
    return numbered


def _line_numbers(lines):
    """The words of twenty or more numbers one below the other, one step per line: the line numbers of a manuscript, or
    the first or last column of a table."""
    groups = collections.defaultdict(list)
    for line in lines:
        for word in (line.words[0], line.words[-1]):
            if re.fullmatch(r'\d{1,4}', word.text):
                groups[round(word.x1 / 4)].append(word)
    for key in list(groups):
        near = {id(w): w for k in (key - 1, key, key + 1) for w in groups.get(k, [])}
        group = sorted(near.values(), key=lambda w: -w.middle)
        steps = [int(b.text) - int(a.text) for a, b in zip(group, group[1:])]
        if len(group) >= 20 and steps.count(1) >= .85 * len(steps):
            return group
    return []


def _beside_text(numbers, lines):
    """Whether most of what stands at the height of the numbers is running text; beside a table's numbers are cells."""
    own = {id(w) for w in numbers}
    words = sorted((w for line in lines for w in line.words if id(w) not in own), key=lambda w: w.x0)
    runs = []
    for number in numbers:
        row = [w for w in words if abs(w.middle - number.middle) < .6 * number.size]
        if row:
            runs += _cells(row, 1.5 * max(w.size for w in row))
    long = sum(run[-1].x1 - run[0].x0 >= 12 * run[0].size for run in runs)
    return long * 2 > len(runs)


def _place(numbers):
    """Where a column of numbers stands: its usual left and right end."""
    return [sorted(ends)[len(numbers) // 2] for ends in ([w.x0 for w in numbers], [w.x1 for w in numbers])]


def _in_place(numbers, places):
    """Whether the numbers stand where the line numbers beside the text stand. They are set to the left or to the right."""
    left, right = _place(numbers)
    near = .6 * numbers[0].size
    return any(abs(left - x0) < near or abs(right - x1) < near for x0, x1 in places)


def _without(lines, gone):
    kept = []
    for line in lines:
        line.words = [w for w in line.words if id(w) not in gone]
        if line.words:
            line.measure()
            kept.append(line)
    return kept


def _running_heads(pages):
    """Lines, digits ignored, at the top or bottom of many pages. Left and right pages often carry different
    heads, so a fifth of the pages is enough for words; bare numbers need half."""
    seen = collections.Counter()
    for page in pages:
        seen.update({_key(line) for line in page.lines if line.base > page.height * .9 or line.base < page.height * .1})
    return {key for key, count in seen.items()
            if (count >= max(3, len(pages) / 5) and re.search(r'[^\W\d_]', key)) or (len(pages) > 2 and count * 2 > len(pages))}


def _in_margin(line, page, heads):
    if line.base > page.height * .9 or line.base < page.height * .1:
        if _key(line) in heads:
            return True
    return bool(_PAGE_NUMBER.fullmatch(line.text)) and (line.base < page.height * .1 or line.base > page.height * .93)


def _key(line):
    return re.sub(r'\d+', '#', line.text)
