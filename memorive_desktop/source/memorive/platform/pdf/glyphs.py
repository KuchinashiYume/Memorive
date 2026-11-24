"""Which character each glyph of a PDF stands for.

PDFium gives a character's Unicode when the PDF says it. Three kinds of fonts need more, and each is decided
as a whole once every page has been read:

- Fonts in our audited tables (old_font_tables.py), known by the SHA-256 of the embedded program. The table says what a code
  shows, also where the PDF's own map is wrong (a range dash mapped to "e").
- Fonts without a map. PDFium then hands out the font's own code and reports a map error. Read as Latin-1
  that is a wrong character with nothing to show for it (a plus-minus sign read as 6). A text font follows
  Adobe StandardEncoding if its codes give letters as often there as European languages have them. A font's
  name says nothing: PDFs deal out the codes of TeX's symbol fonts anew and keep the name.
- Everything else of that kind, and private-use characters of unknown fonts, becomes U+FFFD, so that the
  page OCR and the damage checks see it. A wrong letter would be worse than a gap.
"""
from __future__ import annotations

import collections
import ctypes
import hashlib
import math
import re

import pypdfium2.raw as c

from memorive.platform.pdf.old_font_tables import (
    C_FONT_SHA256, FOUNDER_EU_GLYPHS, PUA_LIGATURES, SYMBOL_FONT_SHA256, SYMBOL_GLYPHS, TYPE1_NAMES, TYPE1_RULES,
    YMATH_FONT_SHA256)

UNKNOWN = '\ufffd'
_LIGATURES = dict(zip('ﬀﬁﬂﬃﬄﬅﬆ', ('ff', 'fi', 'fl', 'ffi', 'ffl', 'st', 'st')))     # words are searched by their letters
_HAN = re.compile(r'[㐀-鿿]')
_FOUNDER_EU_NAME = re.compile(r'EU-[A-Z0-9]+')
_AUDITED_NAMES = frozenset(TYPE1_NAMES) | set(SYMBOL_FONT_SHA256) | set(C_FONT_SHA256) | set(YMATH_FONT_SHA256)

# Adobe StandardEncoding above ASCII, the encoding of Type 1 text fonts from before text maps. All 702 codes of
# the text fonts in the audited tables agree with it.
_STANDARD = {
    0xA1: '¡', 0xA2: '¢', 0xA3: '£', 0xA4: '⁄', 0xA5: '¥', 0xA6: 'ƒ', 0xA7: '§', 0xA8: '¤', 0xA9: "'", 0xAA: '“',
    0xAB: '«', 0xAC: '‹', 0xAD: '›', 0xAE: 'fi', 0xAF: 'fl', 0xB1: '–', 0xB2: '†', 0xB3: '‡', 0xB4: '·', 0xB6: '¶',
    0xB7: '•', 0xB8: '‚', 0xB9: '„', 0xBA: '”', 0xBB: '»', 0xBC: '…', 0xBD: '‰', 0xBF: '¿', 0xD0: '—', 0xE1: 'Æ',
    0xE3: 'ª', 0xE8: 'Ł', 0xE9: 'Ø', 0xEA: 'Œ', 0xEB: 'º', 0xF1: 'æ', 0xF5: 'ı', 0xF8: 'ł', 0xF9: 'ø', 0xFA: 'œ',
    0xFB: 'ß', 0xC1: '\u0300', 0xC2: '\u0301', 0xC3: '\u0302', 0xC4: '\u0303', 0xC5: '\u0304', 0xC6: '\u0306', 0xC7: '\u0307', 0xC8: '\u0308', 0xCA: '\u030a',
    0xCB: '\u0327', 0xCD: '\u030b', 0xCE: '\u0328', 0xCF: '\u030c'}

# How often each letter stands in a text, in percent: the mean of English, German and French.
_LETTER_SHARE = dict(zip('abcdefghijklmnopqrstuvwxyz', (
    7.4, 1.4, 3.1, 4.4, 14.6, 1.7, 2.0, 3.8, 7.0, .3, .7, 4.3, 2.6, 7.9, 5.3, 1.7, .5, 6.6, 7.1, 7.5, 4.4, 1.2, 1.5, .2,
    .7, .5)))
# How alike a font's letters must be (see _likeness). Of pieces of 26 papers with the letters dealt out anew, 1 in
# 5,000 passed .87 with 200 letters or more, and 1 in 240 passed .80 with fewer.
_LIKE_ALONE, _LIKE_BESIDE = .87, .80


def font_program(font) -> bytes:
    """The embedded font file, as it lies in the PDF after decompression."""
    size = ctypes.c_size_t()
    if not c.FPDFFont_GetFontData(font, None, 0, size) or not size.value:
        return b''
    data = (ctypes.c_uint8 * size.value)()
    c.FPDFFont_GetFontData(font, data, size.value, size)
    return bytes(data)


def _needs_deciding(code: int, unmapped: bool) -> bool:
    return unmapped or code < 32 or 0x7F <= code <= 0x9F or code == 0xFFFD or 0xE000 <= code <= 0xF8FF


class _Handle:
    """A font as PDFium hands it out while a document is open. Its program is read only when it is asked for."""

    __slots__ = ('raw', 'name', 'audited_name', '_digest')

    def __init__(self, raw, name):
        self.raw = raw
        self.name = name.split('+', 1)[-1]
        self.audited_name = self.name in _AUDITED_NAMES or bool(_FOUNDER_EU_NAME.fullmatch(self.name))
        self._digest = None

    @property
    def digest(self) -> str:
        if self._digest is None:
            program = font_program(self.raw)
            self._digest = hashlib.sha256(program).hexdigest() if program else ''
        return self._digest


class _Font:
    """A font over the whole document, with its characters that are still to be decided."""

    __slots__ = ('name', 'digest', 'waiting')

    def __init__(self, name, digest):
        self.name, self.digest = name, digest
        self.waiting = []            # (page number, char, code, unmapped)


class Glyphs:
    """The fonts of one document and what their codes stand for."""

    def __init__(self):
        self.page_number = 0
        self._handles = {}
        self._fonts = {}
        self._language = set()       # fonts that read as language
        self.exact, self.assumed, self.unknown = set(), set(), set()
        self.recovered = 0
        self.conflicts = collections.defaultdict(collections.Counter)   # page: {Founder EU font: Han characters}

    def opened(self):
        """A document was opened: the handles of the one before are gone."""
        self._handles = {}

    def handle(self, text_object) -> _Handle | None:
        raw = c.FPDFTextObj_GetFont(text_object)
        if not raw:
            return None
        address = ctypes.cast(raw, ctypes.c_void_p).value
        known = self._handles.get(address)
        if known is None:
            name = ctypes.create_string_buffer(128)
            c.FPDFFont_GetBaseFontName(raw, name, 128)
            known = self._handles[address] = _Handle(raw, name.value.decode('latin-1'))
        return known

    def read(self, char, handle, code: int, unmapped: bool) -> None:
        """Set char.text now, or keep the character until every page has been read."""
        if handle is None or not (handle.audited_name or _needs_deciding(code, unmapped)):
            plain = chr(code)
            char.text = UNKNOWN if _needs_deciding(code, unmapped) else _LIGATURES.get(plain, plain)
            return
        key = (handle.name, handle.digest)
        if key not in self._fonts:
            self._fonts[key] = _Font(*key)
        self._fonts[key].waiting.append((self.page_number, char, code, unmapped))

    def decide(self) -> None:
        """Set the text of every character that was kept: after the whole document, or page by page."""
        self._language |= {font for font in self._fonts.values() if _reads_as_language(font.waiting, beside=False)}
        for font in self._fonts.values():
            if not font.waiting:
                continue
            exact = _audited(font.digest, {code for _, _, code, _ in font.waiting})
            meaning = exact or self._meaning(font)
            if exact:
                self.exact.add(font.name)
            for page, char, code, unmapped in font.waiting:
                undecided = _needs_deciding(code, unmapped)
                text = meaning.get(code, UNKNOWN) if undecided or exact else chr(code)
                char.text = _LIGATURES.get(text, text)
                self.recovered += text not in (UNKNOWN, chr(code))
                if _FOUNDER_EU_NAME.fullmatch(font.name) and _HAN.match(char.text):
                    self.conflicts[page][font.name] += 1
            font.waiting = []

    def _meaning(self, font) -> dict:
        """What the codes of a font outside the tables show; empty when nothing is known about it."""
        if not any(_needs_deciding(code, unmapped) for _, _, code, unmapped in font.waiting):
            return {}
        if font in self._language or (self._language and _reads_as_language(font.waiting, beside=True)):
            self.assumed.add(font.name)
            return {**{code: chr(code) for code in range(32, 127)}, **_STANDARD}
        self.unknown.add(font.name)
        return {}

    def old_font_family(self) -> str | None:
        """Fonts whose characters PDFium alone cannot give (old_font_tables.py): their name, or None."""
        digests = {digest for _, digest in self._fonts}
        if digests >= set(C_FONT_SHA256.values()):
            return 'C-number fonts'
        return 'YMath fonts' if digests & set(YMATH_FONT_SHA256.values()) else None


def _audited(digest: str, used: set) -> dict:
    """The table of this very font program, if it covers every code in use. A program can be embedded with
    another encoding; a code outside the table shows that, and then the table says nothing."""
    tables = []
    if digest in TYPE1_RULES:
        tables.append([pair for code, given, text in TYPE1_RULES[digest]['glyphs'].values()
                       for pair in ((code, text), (given, text)) if pair[0] != 0xFFFD])
    if digest in FOUNDER_EU_GLYPHS:
        tables.append([pair for given, text in FOUNDER_EU_GLYPHS[digest].values() for pair in ((given, text), (ord(text), text))])
    tables.append([(code, text) for (program, code, _, _), text in SYMBOL_GLYPHS.items() if program == digest])
    tables.append([(given, text) for (given, _), text in PUA_LIGATURES.get(digest, {}).items()])
    for pairs in tables:
        table = dict(pairs)
        if pairs and len(set(pairs)) == len(table) and used <= table.keys():
            return table
    return {}


def _reads_as_language(waiting: list, *, beside: bool) -> bool:
    """Whether a font's codes, read in StandardEncoding, are text of a European language. A font whose codes
    were dealt out anew would give wrong words. beside: another font of the document is such text, so that
    a short one, of headings or of a caption, is judged by the letters it has."""
    letters = collections.Counter(chr(code) for _, _, code, unmapped in waiting
                                  if unmapped and code < 127 and chr(code).isalpha())
    count = sum(letters.values())
    if len(letters) < 14 or (count < 200 and not beside):
        return False
    return _likeness(letters) >= (_LIKE_BESIDE if count < 200 else _LIKE_ALONE)


def _likeness(letters) -> float:
    """How alike the shares of the letters are to those of European languages: the cosine, at most 1."""
    share = collections.Counter()
    for letter, count in letters.items():
        share[letter.lower()] += count
    product = sum(share[x] * usual for x, usual in _LETTER_SHARE.items())
    return product / math.sqrt(sum(n * n for n in share.values()) * sum(n * n for n in _LETTER_SHARE.values()))
