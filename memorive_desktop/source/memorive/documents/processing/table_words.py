"""What a sentence or a card says of a paper's table, by its words alone: the values it states, the table it names
(Table 3, 表 3), the rows and columns it names, and which caption is a table's own. Both checks that compare words with
tables read them here: the card review's on a comparison (documents/card_review/table_conditions.py) and the research
workspace's on one sentence (research/workspace/sentence_check.py, entry_evidence.py). Nothing is read from disk.
"""
from __future__ import annotations

import re
from decimal import Decimal

from memorive.documents.processing.chinese_structure import HAN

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
HEADED = re.compile(f'[A-Za-z0-9{HAN}]')
# Words too common to tell two captions apart.
COMMON = frozenset('a an and are as at be by fig figure for from in is it its of on or tab table than that the their '
                   'these this to was were when where which with'.split())
# Mask the unit before names so a value such as 21.43s remains a number.
UNIT = r'(?:([%％]|per ?cent(?:age points?)?|个百分点)|(seconds?|secs?|s|秒))'
UNIT_SUFFIX = re.compile(r'(?<=\d)\s*' + UNIT + r'(?![A-Za-z])', re.I)
HEADER_UNIT = re.compile(r'\s*\(\s*' + UNIT + r'\s*\)\s*$', re.I)
SENTENCE_END = re.compile(r'(?<=[.!?])\s+(?=\S)|(?<=[。！？；;])|\n\s*\n')


def stated(text):
    """The values a text states, in order and once each: {value as written, unit ('%', 's' or None)}."""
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


def names(sentence, label):
    """Whether the sentence has a header as words of its own: ResNet-152 is not ResNet-15. A header of marks alone ('-')
    names nothing."""
    label = clean(label)
    return bool(HEADED.search(label)) and re.search(r'(?<![A-Za-z0-9])' + r'\s+'.join(map(re.escape, label.split()))
                                     + r'(?![A-Za-z0-9])', sentence, re.I) is not None


def clean(said):
    return ' '.join(MARKS.sub(' ', said or '').split())


def named_rows(said, heads):
    """The rows a sentence names, of heads {number: row header}: a header named inside a longer one named is not
    (ResNet-34 of ResNet-34 B)."""
    rows = {n for n, head in heads.items() if names(said, head)}
    return {n for n in rows if not any(m != n and len(heads[m]) > len(heads[n])
                                       and heads[n].lower() in heads[m].lower() for m in rows)}


def named_columns(said, header):
    """The columns after the first a sentence names, by their header without its unit or by the words of it no other
    column has (top-1 of 'top-1 err.')."""
    words = [set(h.split()) for h in header[1:]]
    shared = set.intersection(*words) if words else set()
    return {n for n, h in enumerate(header) if n and (names(said, h) or (
        set(h.split()) - shared and all(names(said, w.strip(',;:')) for w in set(h.split()) - shared)))}


def own_captions(sides):
    """The caption of each table in order, of sides [(caption right above it, caption right below it)], each None when
    there is none. A paper puts its captions on one side of its tables: the side of the first caption only one table
    can have (one between two tables could be either's), above when there is none. A table without a caption on that
    side takes one on the other side that no other table can have."""
    shared = {above for above, _below in sides} & {below for _above, below in sides} - {None}
    side = next((n for pair in sides for n, caption in enumerate(pair) if caption is not None and caption not in shared), 0)
    return [pair[side] if pair[side] is not None else pair[1 - side] if pair[1 - side] not in shared else None
            for pair in sides]
