"""Takes out of the pages what stands around the text: running heads, page numbers, line numbers."""
from __future__ import annotations

import collections
import re

_PAGE_NUMBER = re.compile(r'[-–\s]*\d{1,4}[-–\s]*')


def take_out(pages) -> bool:
    """Take the margins out of every page; whether line numbers were among them."""
    numbers = [_line_numbers(page.lines) for page in pages]
    numbered = sum(bool(found) for found in numbers) * 2 > len(pages)   # a manuscript; on single pages they are table columns
    if numbered:
        for page, found in zip(pages, numbers):
            page.lines = _without(page.lines, found)
    heads = _running_heads(pages)
    for page in pages:
        page.lines = [line for line in page.lines if not _in_margin(line, page, heads)]
    return numbered


def _line_numbers(lines):
    """The numbers down the margin of a manuscript, one step per line: the ids of their words."""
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
            return {id(w) for w in group}
    return set()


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
