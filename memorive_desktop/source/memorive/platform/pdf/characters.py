"""Reads the pages of a PDF with PDFium: characters into words, words into lines, and what else a page shows.

Coordinates are in points from the lower left corner of the page as its text stands upright: a page whose
text runs sideways (a wide table on a turned page) is turned first. The order of the lines is PDFium's, which
is the order of the page's content.
"""
from __future__ import annotations

import collections
import ctypes
import math
import re
import statistics
from dataclasses import dataclass, field

import pypdfium2.raw as c

from memorive.platform.pdf.glyphs import Glyphs, UNKNOWN
from memorive.platform.pdf.native import LOCK, REOPEN_AFTER, open_document

SOFT_HYPHEN = '\u00ad'      # a hyphen at the end of a line, where the word goes on
_SPACE, _LINE_END, _HYPHEN_END = object(), object(), object()
_BOLD = re.compile(r'bold|cmbx|black|heavy|demi|nimbus\w*-medi|[-.]bi?$', re.I)
_INVISIBLE = 3         # the text render mode of a hidden OCR layer


@dataclass(slots=True)
class Char:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    size: float      # the font size as drawn
    base: float      # y of the baseline
    bold: bool


class Word:
    __slots__ = ('chars', 'x0', 'y0', 'x1', 'y1', 'size', 'base', 'bold')

    def __init__(self, chars):
        self.chars = chars
        self.x0 = min(ch.x0 for ch in chars)
        self.x1 = max(ch.x1 for ch in chars)
        self.y0 = min(ch.y0 for ch in chars)
        self.y1 = max(ch.y1 for ch in chars)
        self.size = max(ch.size for ch in chars)
        self.base = statistics.median(ch.base for ch in chars if ch.size > self.size * .85)
        self.bold = sum(ch.bold for ch in chars) * 2 > len(chars)

    @property
    def text(self):
        return ''.join(ch.text for ch in self.chars)

    @property
    def middle(self):
        return (self.y0 + self.y1) / 2


class Line:
    __slots__ = ('words', 'x0', 'x1', 'size', 'base', 'bold', 'place')

    def __init__(self, words, place=0):
        self.words = words
        self.place = place          # where it comes among everything the page draws
        self.measure()

    def measure(self):
        self.x0 = min(w.x0 for w in self.words)
        self.x1 = max(w.x1 for w in self.words)
        sizes = collections.Counter(round(ch.size, 1) for w in self.words for ch in w.chars)
        self.size = max(sizes, key=lambda size: (sizes[size], size))
        bases = [ch.base for w in self.words for ch in w.chars if abs(ch.size - self.size) < .06 * self.size + .05]
        self.base = statistics.median(bases)
        long = [w for w in self.words if len(w.chars) > 1] or self.words
        self.bold = all(w.bold for w in long)

    @property
    def text(self):
        return ' '.join(w.text for w in self.words)

    @property
    def plain(self):
        return self.text.replace(SOFT_HYPHEN, '-')


@dataclass
class Page:
    number: int
    width: float = 0
    height: float = 0
    turned: bool = False                             # the text ran sideways
    angle: int = 0                                   # the way it ran
    bounds: tuple = (0, 0, 0, 0)                     # left, bottom, right, top of the page in the file's own measure
    lines: list = field(default_factory=list)
    asides: list = field(default_factory=list)       # lines running another way: axis labels, a stamp in the margin
    rules: list = field(default_factory=list)        # thin horizontal lines: (y, x0, x1)
    pictures: list = field(default_factory=list)     # boxes of images and drawings: (x0, y0, x1, y1)
    chars: int = 0
    unknown_glyphs: int = 0                          # characters nobody can name (U+FFFD)
    hidden: int = 0                                  # characters of an invisible layer
    image_share: float = 0                           # the largest image, as a share of the page
    inked_blanks: dict = field(default_factory=dict)  # font: shapes drawn where the PDF says "space"
    picture_places: list = field(default_factory=list)  # where the images come among everything the page draws


def read_pages(path) -> tuple[list[Page], Glyphs]:
    glyphs = Glyphs()
    pages = []
    with LOCK:
        document = open_document(path)
        try:
            for index in range(len(document)):
                if index and index % REOPEN_AFTER == 0:
                    document.close()
                    document = open_document(path)
                    glyphs.opened()
                raw_page = document[index]
                pages.append(read_page(raw_page, index + 1, glyphs))
                raw_page.close()
        finally:
            document.close()
    glyphs.decide()
    for page in pages:
        page.unknown_glyphs = sum(w.text.count(UNKNOWN) for line in (*page.lines, *page.asides) for w in line.words)
        page.lines = _join_split_lines(page.lines, turned=page.turned)
    return pages, glyphs


def read_page(raw_page, number, glyphs) -> Page:
    """Needs the lock. Some characters get their text only from glyphs.decide()."""
    glyphs.page_number = number
    page = Page(number, bounds=raw_page.get_bbox())
    textpage = raw_page.get_textpage()
    items = _items(textpage, glyphs, page, _places(raw_page, page))
    angles = collections.Counter(style.angle for _, style, _ in items if style is not None)
    angle = angles.most_common(1)[0][0] if angles else 0
    page.turned = angle in (90, 180, 270)
    page.angle = angle if page.turned else 0
    turn, page.width, page.height = _turned(page.bounds, page.angle)
    _fill_lines(page, items, angle, turn)
    textpage.close()
    _read_drawings(raw_page, page, turn)
    return page


# ---- characters ------------------------------------------------------------

class _Style:
    """What the characters of one text object share."""

    __slots__ = ('handle', 'size', 'angle', 'bold', 'hidden', 'place')

    def __init__(self, handle, size, angle, bold, hidden, place):
        self.handle, self.size, self.angle, self.bold, self.hidden = handle, size, angle, bold, hidden
        self.place = place


def _items(textpage, glyphs, page, places):
    """The page's characters in PDFium's order as (Char or a gap, style, (x, y) of the origin)."""
    raw = textpage.raw
    styles, items = {}, []
    left, right, bottom, top, ox, oy = (ctypes.c_double() for _ in range(6))
    high = 0
    for i in range(textpage.count_chars()):
        code = c.FPDFText_GetUnicode(raw, i)
        if code in (10, 13):
            items.append((_LINE_END, None, None))
            continue
        generated = c.FPDFText_IsGenerated(raw, i) == 1
        text_object = c.FPDFText_GetTextObject(raw, i)
        style = _style(raw, i, text_object, styles, glyphs, places) if text_object else None
        unmapped = c.FPDFText_HasUnicodeMapError(raw, i) == 1
        if 0xD800 <= code <= 0xDBFF:           # the first half of a character beyond the basic plane
            high = code
            continue
        if 0xDC00 <= code <= 0xDFFF:
            code = 0x10000 + ((high - 0xD800) << 10) + (code - 0xDC00) if high else 0xFFFD
        high = 0
        soft = (code in (0xAD, 0xFFFE) and not unmapped) or (code == 2 and c.FPDFText_IsHyphen(raw, i) == 1)
        if style is None or (generated and not soft):
            items.append((_SPACE, None, None))
            continue
        if code in (0x200B, 0xFEFF):           # zero width
            continue
        c.FPDFText_GetCharBox(raw, i, left, right, bottom, top)
        if not soft and not unmapped and code and chr(code).isspace():
            if top.value - bottom.value > .5 and right.value - left.value > .5:
                shape = (round((right.value - left.value) / style.size, 1), round((top.value - bottom.value) / style.size, 1))
                page.inked_blanks.setdefault(style.handle.name if style.handle else '', set()).add(shape)
            items.append((_SPACE, None, None))
            continue
        c.FPDFText_GetCharOrigin(raw, i, ox, oy)
        char = Char(SOFT_HYPHEN, left.value, bottom.value, right.value, top.value, style.size, oy.value, style.bold)
        if not soft:
            glyphs.read(char, style.handle, code, unmapped)
        page.chars += 1
        page.hidden += style.hidden
        items.append((char, style, (ox.value, oy.value)))
        if soft:
            items.append((_HYPHEN_END, None, None))
    return items


def _style(raw, i, text_object, styles, glyphs, places):
    address = ctypes.cast(text_object, ctypes.c_void_p).value
    known = styles.get(address)
    if known is None:
        handle = glyphs.handle(text_object)
        matrix = c.FS_MATRIX()
        c.FPDFText_GetMatrix(raw, i, matrix)
        size = c.FPDFText_GetFontSize(raw, i) * math.hypot(matrix.c, matrix.d)
        degrees = math.degrees(math.atan2(matrix.b, matrix.a)) % 360
        angle = round(degrees / 90) * 90 % 360
        if min(abs(degrees - angle), 360 - abs(degrees - angle)) > 12:
            angle = -1                         # slanted: a watermark, a label along a line
        known = styles[address] = _Style(handle, max(size, .1), angle, bool(handle and _BOLD.search(handle.name)),
                                         c.FPDFTextObj_GetTextRenderMode(text_object) == _INVISIBLE, places.get(address, 0))
    return known


def _places(raw_page, page):
    """{text object: its place among everything the page draws}; the images' places go to the page."""
    places = {}

    def visit(obj, depth):
        kind = c.FPDFPageObj_GetType(obj)
        if kind == c.FPDF_PAGEOBJ_TEXT:
            places[ctypes.cast(obj, ctypes.c_void_p).value] = len(places) + len(page.picture_places)
        elif kind == c.FPDF_PAGEOBJ_IMAGE:
            page.picture_places.append(len(places) + len(page.picture_places))
        elif kind == c.FPDF_PAGEOBJ_FORM and depth < 4:
            for index in range(c.FPDFFormObj_CountObjects(obj)):
                visit(c.FPDFFormObj_GetObject(obj, index), depth + 1)

    for index in range(c.FPDFPage_CountObjects(raw_page.raw)):
        visit(c.FPDFPage_GetObject(raw_page.raw, index), 0)
    return places


def has_pictures(raw_page) -> bool:
    page = Page(0)
    _places(raw_page, page)
    return bool(page.picture_places)


def _turned(box, angle):
    """(a function giving the place of a point once the text stands upright, page width, page height)."""
    left, bottom, right, top = box
    width, height = right - left, top - bottom
    if angle == 90:
        return lambda x, y: (y - bottom, right - x), height, width
    if angle == 180:
        return lambda x, y: (right - x, top - y), width, height
    if angle == 270:
        return lambda x, y: (top - y, x - left), height, width
    return lambda x, y: (x - left, y - bottom), width, height


# ---- words and lines -------------------------------------------------------

def _fill_lines(page, items, angle, turn):
    words, chars = [], []
    direction, place = angle, 0
    hyphen = None           # the last character, when it was a hyphen at the end of a line

    def end_word():
        if chars:
            words.append(Word(list(chars)))
            chars.clear()

    def end_line():
        end_word()
        if words:
            (page.lines if direction == angle else page.asides).append(Line(list(words), place))
            words.clear()

    for char, style, origin in items:
        if char is _LINE_END:
            end_line()
        elif char is _SPACE:
            end_word()
        elif char is _HYPHEN_END:
            hyphen = chars[-1]
            end_word()
        else:
            if style.angle != direction:
                end_line()
                direction = style.angle
            (xa, ya), (xb, yb) = turn(char.x0, char.y0), turn(char.x1, char.y1)
            char.x0, char.x1, char.y0, char.y1 = min(xa, xb), max(xa, xb), min(ya, yb), max(ya, yb)
            char.base = turn(*origin)[1]
            # PDFium runs on over a hyphen at the end of a line; the line still ends there.
            if hyphen is not None and (char.x0 < hyphen.x0 or abs(char.base - hyphen.base) > .5 * char.size):
                end_line()
            hyphen = None
            # PDFium can omit the space even across separately positioned table columns.
            if chars and char.x0 - chars[-1].x1 > max(char.size, chars[-1].size):
                end_word()
            if not words and not chars:
                place = style.place
            chars.append(char)
    end_line()


def _join_split_lines(lines, turned):
    """PDFium breaks a line at raised or lowered characters, and a sideways one at every wide gap, such as
    between the cells of a table; put those pieces back into their line."""
    out = []
    for line in lines:
        if out:
            last = out[-1]
            size = max(last.size, line.size)
            gap = line.x0 - last.x1
            small = min(last.size, line.size) < .86 * size
            step = abs(line.base - last.base)
            # A raised or lowered piece, or the rest of the line after one.
            piece = step < .66 * size and -.5 * size < gap < 1.4 * size and (small or step < .13 * size)
            if piece or (turned and step < .13 * size and gap > 0):
                last.words = sorted(last.words + line.words, key=lambda w: w.x0)
                _glue(last)
                last.measure()
                continue
        out.append(line)
    return out


def _glue(line):
    """Join words that touch, such as a symbol and its exponent."""
    words = [line.words[0]]
    for word in line.words[1:]:
        before = words[-1]
        big = max(word.size, before.size)
        if word.x0 - before.x1 < .12 * big and min(word.size, before.size) < .86 * big:
            words[-1] = Word(before.chars + word.chars)
        else:
            words.append(word)
    line.words = words


# ---- blocks ----------------------------------------------------------------

@dataclass
class Block:
    number: int          # among the text and the images of the page, in the order they are drawn
    box: tuple           # left, top, right, bottom on the unrotated page, from its upper left corner
    lines: list


def text_blocks(page) -> list[Block]:
    """The lines of a page in blocks: those that stand under each other at the distance of a paragraph."""
    groups = []
    for line in _join_split_lines(page.lines, page.turned):
        last = groups[-1][-1] if groups else None
        step = last.base - line.base if last else 0
        if last and 0 < step < 1.7 * max(last.size, line.size) and line.x0 < last.x1 and line.x1 > last.x0:
            groups[-1].append(line)
        else:
            groups.append([line])
    groups += [[line] for line in page.asides]
    groups.sort(key=lambda group: group[0].place)
    return [Block(k + sum(place < group[0].place for place in page.picture_places), _box_on_page(group, page), group)
            for k, group in enumerate(groups)]


def _box_on_page(group, page):
    x0, x1 = min(line.x0 for line in group), max(line.x1 for line in group)
    y0, y1 = min(line.base - .25 * line.size for line in group), max(line.base + line.size for line in group)
    if group[0] in page.asides:             # its words were not turned upright for reading; the box of its letters is
        y0, y1 = min(w.y0 for line in group for w in line.words), max(w.y1 for line in group for w in line.words)
    left, bottom, right, top = page.bounds
    corners = {0: ((x0, y0), (x1, y1)), 90: ((right - left - y0, x0), (right - left - y1, x1)),
               180: ((right - left - x0, top - bottom - y0), (right - left - x1, top - bottom - y1)),
               270: ((y0, top - bottom - x0), (y1, top - bottom - x1))}[page.angle]
    xs, ys = [p[0] for p in corners], [top - bottom - p[1] for p in corners]
    return (min(xs), min(ys), max(xs), max(ys))


# ---- what is drawn ---------------------------------------------------------

def _read_drawings(raw_page, page, turn):
    area = max(page.width * page.height, 1)
    count = c.FPDFPage_CountObjects(raw_page.raw)
    for index in range(count):
        for kind, x0, y0, x1, y1 in _drawn(c.FPDFPage_GetObject(raw_page.raw, index), _IDENTITY, 0):
            (xa, ya), (xb, yb) = turn(x0, y0), turn(x1, y1)
            x0, x1, y0, y1 = min(xa, xb), max(xa, xb), min(ya, yb), max(ya, yb)
            if kind == c.FPDF_PAGEOBJ_PATH and y1 - y0 < 2.5 and x1 - x0 > 15:
                page.rules.append([(y0 + y1) / 2, x0, x1])
            elif x1 - x0 < .95 * page.width or y1 - y0 < .95 * page.height:      # not the page's background
                page.pictures.append((x0, y0, x1, y1))
            if kind == c.FPDF_PAGEOBJ_IMAGE:
                page.image_share = max(page.image_share, (x1 - x0) * (y1 - y0) / area)
    page.rules = _merged_rules(page.rules)


_IDENTITY = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def _drawn(obj, outer, depth):
    """(kind, box) of the paths, images and shadings in an object, forms opened."""
    kind = c.FPDFPageObj_GetType(obj)
    if kind == c.FPDF_PAGEOBJ_FORM and depth < 4:
        matrix = c.FS_MATRIX()
        c.FPDFPageObj_GetMatrix(obj, matrix)
        inner = _times((matrix.a, matrix.b, matrix.c, matrix.d, matrix.e, matrix.f), outer)
        for index in range(c.FPDFFormObj_CountObjects(obj)):
            yield from _drawn(c.FPDFFormObj_GetObject(obj, index), inner, depth + 1)
    elif kind in (c.FPDF_PAGEOBJ_PATH, c.FPDF_PAGEOBJ_IMAGE, c.FPDF_PAGEOBJ_SHADING):
        left, bottom, right, top = (ctypes.c_float() for _ in range(4))
        if c.FPDFPageObj_GetBounds(obj, left, bottom, right, top):
            corners = [_place(x, y, outer) for x in (left.value, right.value) for y in (bottom.value, top.value)]
            xs, ys = [x for x, _ in corners], [y for _, y in corners]
            yield kind, min(xs), min(ys), max(xs), max(ys)


def _times(m, n):
    """The matrix that applies m, then n."""
    return (m[0] * n[0] + m[1] * n[2], m[0] * n[1] + m[1] * n[3], m[2] * n[0] + m[3] * n[2], m[2] * n[1] + m[3] * n[3],
            m[4] * n[0] + m[5] * n[2] + n[4], m[4] * n[1] + m[5] * n[3] + n[5])


def _place(x, y, m):
    return x * m[0] + y * m[2] + m[4], x * m[1] + y * m[3] + m[5]


def _merged_rules(found):
    """Rules from top to bottom; pieces of one rule become one."""
    merged = []
    for y, x0, x1 in sorted(found, key=lambda r: (-r[0], r[1])):
        for m in reversed(merged):
            if m[0] - y >= 1.5:
                merged.append([y, x0, x1])
                break
            if x0 <= m[2] + 4 and x1 >= m[1] - 4:
                m[1], m[2] = min(m[1], x0), max(m[2], x1)
                break
        else:
            merged.append([y, x0, x1])
    return merged
