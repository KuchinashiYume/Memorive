"""What a sentence or a card says of a paper's table, by its words alone: the values it states, the table it names
(Table 3, 表 3), the rows and columns it names, and which caption is a table's own. Both checks that compare words with
tables read them here: the card review's on a comparison (documents/card_review/table_conditions.py) and the research
workspace's on one sentence (research/workspace/sentence_check.py, entry_evidence.py). Nothing is read from disk.
"""
from __future__ import annotations

import re
import unicodedata
from decimal import Decimal
from typing import NamedTuple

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


# What tells two tables apart is what one caption says and the other does not: a word or a run of Han characters, or a
# number, a letter or a charge with what stands beside it (pH 7, 25 °C, River A, ESI(−)), since 7 alone says nothing.
_DASHES = str.maketrans({c: "-" for c in "−–—‐‑‒﹣"})
_KANA = "ぁ-ヿ"
_TOKEN = re.compile(rf"\((?P<sign>[+-])(?:ve)?\)|(?<=[A-Za-z])(?P<charge>[+-])(?=[ ),.;:/\]]|$)"
                    rf"|(?P<number>\d+(?:,\d{{3}})*(?:\.\d+)?)|(?P<word>[^\W\d_{HAN}{_KANA}]+)|(?P<han>[{HAN}{_KANA}])")
_ROMAN = re.compile(r"[IVX]{1,4}")
# Words that tell no two tables apart, and the Han and kana particles that only join words.
_LINKS = COMMON | set("under during using between among each per all via within various different respective "
                      "respectively result value data summary continued cont".split())
_PARTICLES = frozenset("的为是在与和及对のはをでにとがへや")
# A word and its absence are opposites: "without PAC", 未投加 and "unfiltered" are read as one token, NOT and the word.
NOT = "¬"
_DENIES = frozenset("without no not non".split())
_HAN_DENIES = "未不无無"
_BOTH = re.compile(r"(?:\bwith\s*(?:and|or|/)\s*|有)$", re.I)                  # with and without PAC, 有无PAC
# A citation, whose year is no condition: (Li et al., 2019; Zhao, 2020), Li et al. (2019), 李等（2019）.
_YEARS = r"(?:19|20)\d\d[a-z]?(?:\s*,\s*(?:19|20)\d\d[a-z]?)*"
_NAME = r"[A-ZÀ-Þ][\w'’-]+"
_AUTHORS = rf"(?:{_NAME}(?:(?:\s*,\s*|\s+(?:and|&)\s+){_NAME})*(?:\s+et\s+al\.?\s*,?|\s*,)|[{HAN}]{{1,4}}等\s*,?)\s*{_YEARS}"
_CITED = re.compile(rf"\((?:(?:see|cf\.|e\.g\.,?)\s+)?{_AUTHORS}(?:\s*;\s*{_AUTHORS})*\)|(?:\bet\s+al\.?|等)\s*\(\s*{_YEARS}\s*\)")
_BESIDE = re.compile(r"[\s\-=:~≈(°\"'_]*(?:(?:of|is|was|to|value)\s+|[为是のはが]\s*)?[\s°)]*")
# What stands between the two ends of a range, with their unit or what they are of: 15 °C to 35 °C, pH 4 and pH 10.
_TO = re.compile(r"(?s)(?=.{1,12}$)[^\d.,;:|]*?(?:[-~至到和与]|\b(?:to|and|through)\b)[^\d.,;:|]*")
_LISTED = re.compile(r"\s*(?:[,/\-;&、和与及或と]|and|or|to|vs\.?|versus)?\s*(?:and|or)?\s*")


# Between texts read as one: a number that begins one does not stand beside the word that ends the other.
APART = "\n|\n"


def plain(text):
    return unicodedata.normalize("NFKC", str(text or "")).translate(_DASHES)


class Token(NamedTuple):
    key: str
    kind: str            # word, han, or label: a number, a letter or a charge, which says something only with its neighbour
    beside: frozenset    # what a label stands right beside (ph of pH 7, c of 25 °C); of a word, the digits written to it
    start: int
    end: int


def tokens_of(text):
    """The tokens of a plain text, in order, without the words that tell no two tables apart."""
    found = []
    for m in _TOKEN.finditer(text):
        word, kind = m.group(), m.lastgroup
        if kind == "number":
            found.append((format(Decimal(word.replace(",", "")).normalize(), "f"), "label", m.start(), m.end()))
        elif kind in ("sign", "charge"):
            found.append((m[kind], "label", m.start(), m.end()))
        elif kind == "han":
            if word not in _PARTICLES:
                found.append((NOT if word in _HAN_DENIES else word, "han", m.start(), m.end()))
        # NO of NO3 and nitric oxide, and No of reactor No 1, deny nothing.
        elif word.lower() in _DENIES and word != "NO" and not (
                word.lower() == "no" and re.match(r"\.?\s*\d", text[m.end():m.end() + 9])):
            found.append((NOT, "word", m.start(), m.end()))
        else:
            # A of River A is a label; a of "a river", and A that begins "A river", is not.
            named = word.isupper() and (found and text[max(m.start() - 3, 0):m.start()].rstrip()[-1:].isalnum()
                                        or text.strip() == word)
            key = word.lower()
            if len(key) > 3 and key.endswith("s") and not key.endswith("ss"):
                key = key[:-1]
            if absent := re.fullmatch(r"un(\w{3,}ed)", key):
                key = NOT + absent[1]
            if key not in _LINKS or len(word) == 1 and named:
                found.append((key, "label" if len(word) == 1 or _ROMAN.fullmatch(word) else "word", m.start(), m.end()))
    found = _with_absence(found, text)

    def neighbour(i, step):
        """The word right beside token i, through a list of numbers when it stands in one (25, 35 and 45 °C)."""
        while 0 <= i + step < len(found):
            (_k, _kind, start, end), (key, kind, s, e) = found[i], found[i + step]
            between = text[end:s] if step > 0 else text[e:start]
            if kind != "label" or not key[0].isdigit():
                return key.lstrip(NOT) if _BESIDE.fullmatch(between) else None
            if not _LISTED.fullmatch(between):
                return None
            i += step
        return None

    def beside(i):
        key, kind, start, end = found[i]
        if kind == "word":                                              # enwik8 and text8 are names, not enwik and text
            return frozenset(k for k, _kind, s, _e in found[i + 1:i + 2] if s == end and k[0].isdigit())
        if kind != "label":
            return frozenset()
        near = [found[i + step] for step in (-1, 1) if 0 <= i + step < len(found)]
        direct = {k.lstrip(NOT) for k, _kind, s, e in near if not k[0].isdigit() and _BESIDE.fullmatch(text[e:start] if e <= start else text[end:s])}
        if re.fullmatch(r"(?:19|20)\d\d", key):
            direct.add("year")
        return frozenset(direct or {w for w in (neighbour(i, -1), neighbour(i, 1)) if w})

    return [Token(key, kind, beside(i), start, end) for i, (key, kind, start, end) in enumerate(found)]


def _with_absence(found, text):
    """Tokens with each denied word made one with its denial, and a denial of nothing left out."""
    kept = []
    for key, kind, start, end in found:
        denial = kept.pop() if kept and kept[-1][0] == NOT else None
        if denial and key != NOT and kind != "label" and re.fullmatch(r"[\s\-\w]*", text[denial[3]:start]):
            if _BOTH.search(text[max(denial[2] - 12, 0):denial[2]]):
                kept.append((key, kind, start, end))
            key, start = _opposite(key), denial[2]
        kept.append((key, kind, start, end))
    return [token for token in kept if token[0] != NOT]


def _opposite(key):
    return key[1:] if key.startswith(NOT) else NOT + key


class Said:
    """What a text says: whether it has a label beside the same word, a word, or a run of Han characters."""

    def __init__(self, text):
        self.text = plain(text)
        self.joined = re.sub(r"\s+", "", self.text)
        self.tokens = tokens_of(_CITED.sub(lambda cited: "|" * len(cited[0]), self.text))

    def has(self, part, source):
        """Whether it says a part of another text: each label on its own is enough, of words more than half."""
        labels = [t for t in part if t.kind == "label" and t.beside]
        if labels:
            return any(map(self.label, labels))
        pieces = _pieces([t for t in part if t.kind != "label"])
        return 2 * sum(self._says(piece, source) for piece in pieces) > len(pieces)

    def mentions(self, part, source):
        """Whether it says anything of a part."""
        return any(self._says(piece, source) for piece in _pieces(part))

    def denies(self, part, source):
        """Whether it says the opposite of a word of a part: with PAC of without PAC, unfiltered of filtered."""
        return any(self._says(piece, source, opposite=True) for piece in _pieces(part) if piece[0].kind != "label")

    def unsaid(self, part, source):
        """The tokens of a part it does not say."""
        return [t for piece in _pieces(part) if not self._says(piece, source) for t in piece]

    def covers(self, token):
        """Whether it gives a range that a number of the same thing lies in: pH 4-10, or between pH 4 and pH 10, for pH 7."""
        if not token.key[0].isdigit():
            return False
        near = [t for t in self.tokens if t.key[0].isdigit() and t.beside & token.beside]
        return any(min(ends) < Decimal(token.key) < max(ends) for one, two in zip(near, near[1:])
                   if _TO.fullmatch(self.text[one.end:two.start]) for ends in [(Decimal(one.key), Decimal(two.key))])

    def word(self, token):
        return any(t.key == token.key and (t.beside & token.beside or not token.beside) for t in self.tokens if t.kind == "word")

    def label(self, token):
        return any(t.key == token.key and t.beside & token.beside for t in self.tokens if t.kind == "label")

    def other(self, token):
        """Its labels that say another thing of what the label says (pH 4 for pH 7)."""
        return [t for t in self.tokens if t.kind == "label" and t.key != token.key and t.beside & token.beside]

    def _says(self, piece, source, opposite=False):
        token = piece[0]
        if token.kind == "han":
            return self._run(piece, source, opposite)
        return self.label(token) if token.kind == "label" else self.word(
            token._replace(key=_opposite(token.key)) if opposite else token)

    def _run(self, run, source, opposite):
        """冬 of 冬季 is said with a character beside it; a longer run by itself; 投加 not by 未投加."""
        denied = run[0].key.startswith(NOT)
        start, end = run[0].end - 1 if denied else run[0].start, run[-1].end
        said = re.sub(r"\s+", "", source[start:end])
        before, after = source[:start].rstrip()[-1:], source[end:].lstrip()[:1]
        if len(said) == 1:
            near = [(before, said)] if re.fullmatch(f"[{HAN}{_KANA}]", before) and before not in _HAN_DENIES else []
            near += [(said, after)] if re.fullmatch(f"[A-Za-z{HAN}{_KANA}]", after) else []
        else:
            near = [(said,)]
        polarity = f"[{_HAN_DENIES}]" if denied != opposite else f"(?<![{_HAN_DENIES}])"
        return any(re.search(polarity + re.escape("".join(pair)), self.joined) for pair in near)


def _pieces(part):
    """What a text says or not: each label, each word, each run of Han characters that stand together."""
    pieces = []
    for token in part:
        if token.kind == "han" and pieces and pieces[-1][-1].kind == "han" and pieces[-1][-1].end == token.start:
            pieces[-1].append(token)
        else:
            pieces.append([token])
    return pieces


def shown_as(tokens, text):
    """A condition as its caption writes it, a label with the word it stands beside."""
    start, end = tokens[0].start, tokens[-1].end
    if len(tokens) == 1 and tokens[0].kind != "word":
        near = [t for t in tokens_of(text) if t.key in tokens[0].beside or tokens[0].kind == "han" and t.kind == "han"]
        before = next((t for t in near if t.end <= start and _BESIDE.fullmatch(text[t.end:start])), None)
        after = next((t for t in near if t.start >= end and _BESIDE.fullmatch(text[end:t.start])), None)
        if before and tokens[0].kind == "label" and not (before.kind == "han" and after and after.kind == "word"):
            start = before.start
            if before.key == "第":                                       # 第 1 阶段
                end += len(re.match(f"\\s*[{HAN}]{{0,2}}", text[end:])[0])
            elif before.kind == "han":                                  # 周期 3
                start -= bool(re.fullmatch(f"[{HAN}]", text[max(start - 1, 0):start]))
        elif after:
            end = after.end + len(re.match(r"(?:/\w+)*", text[after.end:])[0])          # 500 mg/L
        elif before:
            start = before.start
    return " ".join((text[start:end] + re.match(r"\w*", text[end:])[0] if tokens[0].kind == "word" else text[start:end]).split())
