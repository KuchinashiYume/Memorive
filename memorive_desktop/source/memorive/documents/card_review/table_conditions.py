"""Whether a number of a comparison stands under the condition the comparison states: two tables of the paper hold the
same row and column, one under that condition, and the number is the other's (10-crop testing with the single-model
table's error, pH 7 with the pH 4 table's DOC). comparison_checks.check_tables asks it for each comparison a card
review checks; it reads the paper's passages, calls no model and only reports, so the card keeps its numbers.

There is no list of conditions. What tells two tables apart is what one caption (or column head) says and the other
table says nowhere: a word or a run of words (winter, 冬季), or a number, a letter or a charge with what stands beside
it (pH 7, 25 °C, River A, ESI(−)), since 7 alone says nothing. The other table may say another thing in that place
(pH 4) or leave it open. A number is reported only when every table that has it in a row and column the comparison
names is such a table; it is not when the comparison says both conditions and gives the number under the right one,
when both tables have the same number there, or when the text gives the number under the stated condition.

What cannot be seen this way is left alone: a condition the card and the caption call by different names (neutral and
pH 7, negative ions and ESI(−)), one no caption or head states, tables without a "Table 3" / "表 3" caption beside
them, a row or a column the two tables name differently, and two conditions mixed up within one table or one sentence.
"""
from __future__ import annotations

import re
import unicodedata
from decimal import Decimal
from difflib import SequenceMatcher
from typing import NamedTuple

from memorive.documents.processing.chinese_structure import HAN
from memorive.documents.processing.table_words import (
    COMMON, LABEL, SENTENCE_END, clean, named_columns, named_rows, own_captions, stated)

_STATEMENTS = ("scale", "applicability")                               # where a comparison gives numbers, with its groups
_SETTING = ("object", "condition", "scale", "time", "scenario")           # where it says what all of them stand under

_DASHES = str.maketrans({c: "-" for c in "−–—‐‑‒﹣"})
_POWER = re.compile(r"(\d+(?:\.\d+)?)\s*[×x]\s*10\s*\^?\s*(-?[1-9]\d?)(?![\d.])")
_SPREAD = re.compile(r"(?:±|\+/-)\s*\d+(?:\.\d+)?")
_GLUED_UNIT = re.compile(r"(?<![\w.-])(\d+\.\d+|\d+(?=[A-Za-zμ]{1,4}[/·]))(?=[A-Za-zμ])")
_CELL = re.compile(r"([-+]?\d+(?:,\d{3})*(?:\.\d+)?)\s*±?\s*(?:\([^()]*\))?\D*")
# What stands after a number and can be its unit: mg/L, g L-1, °C.
_UNIT_AFTER = re.compile(r"\s*([°A-Za-zμ][^\s,;()。，；]*(?:\s+[A-Za-zμ]+\^?-\d)*)")

_KANA = "ぁ-ヿ"
_TOKEN = re.compile(rf"\((?P<sign>[+-])(?:ve)?\)|(?<=[A-Za-z])(?P<charge>[+-])(?=[ ),.;:/\]]|$)"
                    rf"|(?P<number>\d+(?:,\d{{3}})*(?:\.\d+)?)|(?P<word>[^\W\d_{HAN}{_KANA}]+)|(?P<han>[{HAN}{_KANA}])")
_ROMAN = re.compile(r"[IVX]{1,4}")
# Words that tell no two tables apart, and the Han and kana particles that only join words.
_LINKS = COMMON | set("under during using between among each per all via within various different respective "
                      "respectively result value data summary continued cont".split())
_PARTICLES = frozenset("的为是在与和及对のはをでにとがへや")
_BESIDE = re.compile(r"[\s\-=:~≈(°\"'_]*(?:(?:of|is|was|to|value)\s+|[为是のはが]\s*)?[\s°)]*")
_LISTED = re.compile(r"\s*(?:[,/\-;&、和与及或と]|and|or|to|vs\.?|versus)?\s*(?:and|or)?\s*")
# A passage that goes on as a sentence after its "Table 3" is no caption.
_PROSE = re.compile(r"\s+[a-z]{2}|\s*(?:显示|列出|给出|表明|说明|可见|可以|中|[はにのをで])")
_TITLE_END = re.compile(r"(?:(?<=\w{3})(?<![Ff]ig)(?<![Rr]ef)|(?<=[)\]%]))\.(?:\s+(?=[^a-z\s])|\s*$)|。")


def table_cells(text):
    """The cells of each row of a markdown table, the line under its head left out."""
    return [[cell.strip() for cell in line.strip().strip("|").split("|")]
            for line in text.splitlines() if line.strip().startswith("|")
            and not re.fullmatch(r"[\s|:-]+", line)]


def _plain(text):
    return unicodedata.normalize("NFKC", str(text or "")).translate(_DASHES)


def _figures(text):
    """A text with its numbers as stated() reads them: no spread after ±, 1.2 × 10^-3 written out, 3.87mg/L apart."""
    text = _SPREAD.sub(" ", _plain(text))
    text = _POWER.sub(lambda m: format(Decimal(m[1]).scaleb(int(m[2])), "f"), text)
    return _GLUED_UNIT.sub(r"\1 ", text)


def _number(cell):
    """The one number of a cell, without its spread, unit or footnote; None for a range, a name or an empty cell."""
    found = _CELL.fullmatch(re.sub(r"(?<=\d) (?=\d{3}(?!\d))", "", _figures(clean(cell))).strip())
    return Decimal(found[1].replace(",", "")) if found else None


def _unit_key(unit):
    """A unit to compare by: mg·L^-1, mg L-1 and mg/L are one. None for a dash."""
    text = re.sub(r"[\s.·∙]*([a-zμ]+)\^?-(\d)", lambda m: "/" + m[1] + m[2].replace("1", ""), _plain(unit).casefold())
    first, *rest = re.sub(r"[\s.·∙^*()]", "", text).split("/")
    key = "/".join([first, "".join(rest)]) if rest else first
    return key if re.search(r"[^\W_]|%", key) else None


def _certain(unit):
    """A unit key when it is a unit for certain: a word alone can be a word, and so can a bracket (SCOD (soluble COD))."""
    return unit if unit and re.search(r"[°%]|/\w", unit) else None


def _clash(one, other):
    """Whether two units are known and not the same, one being perhaps written short."""
    return one is not None and other is not None and not one.startswith(other) and not other.startswith(one)


class _Value(NamedTuple):
    written: str
    number: Decimal
    unit: str | None

    def equals(self, number):
        """Whether it is a cell's number, rounded or not. One digit is too little to round to."""
        number, places = abs(number), self.number.as_tuple()
        return self.number == number or (len(places.digits) > 1 and places.exponent > number.as_tuple().exponent
                                         and abs(self.number - number) <= Decimal(1).scaleb(places.exponent) / 2)


def _values(text):
    """The values a statement gives, with the units that are units for certain."""
    figures, found = _figures(text), []
    for value in stated(figures):
        written = value["value"]
        at = re.search(rf"(?<![\d.]){re.escape(written)}(?!\d|\.\d)", figures)      # none in 1.2.3
        after = at and _UNIT_AFTER.match(figures, at.end())
        unit = "%" if value["unit"] == "%" else _certain(_unit_key(after[1])) if after else None
        found.append(_Value(written, Decimal(written.replace(",", "")), unit))
    return found


class _Token(NamedTuple):
    key: str
    kind: str            # word, han, or label: a number, a letter or a charge, which says something only with its neighbour
    beside: frozenset    # what a label stands right beside (ph of pH 7, c of 25 °C); of a word, the digits written to it
    start: int
    end: int


def _tokens(text):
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
                found.append((word, "han", m.start(), m.end()))
        else:
            # A of River A is a label; a of "a river", and A that begins "A river", is not.
            named = word.isupper() and (found and text[max(m.start() - 3, 0):m.start()].rstrip()[-1:].isalnum()
                                        or text.strip() == word)
            key = word.lower()
            if len(key) > 3 and key.endswith("s") and not key.endswith("ss"):
                key = key[:-1]
            if key not in _LINKS or len(word) == 1 and named:
                found.append((key, "label" if len(word) == 1 or _ROMAN.fullmatch(word) else "word", m.start(), m.end()))

    def neighbour(i, step):
        """The word right beside token i, through a list of numbers when it stands in one (25, 35 and 45 °C)."""
        while 0 <= i + step < len(found):
            (_k, _kind, start, end), (key, kind, s, e) = found[i], found[i + step]
            between = text[end:s] if step > 0 else text[e:start]
            if kind != "label" or not key[0].isdigit():
                return key if _BESIDE.fullmatch(between) else None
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
        direct = {k for k, _kind, s, e in near if not k[0].isdigit() and _BESIDE.fullmatch(text[e:start] if e <= start else text[end:s])}
        if re.fullmatch(r"(?:19|20)\d\d", key):
            direct.add("year")
        return frozenset(direct or {w for w in (neighbour(i, -1), neighbour(i, 1)) if w})

    return [_Token(key, kind, beside(i), start, end) for i, (key, kind, start, end) in enumerate(found)]


class _Said:
    """What a text says: whether it has a label beside the same word, a word, or a run of Han characters."""

    def __init__(self, text):
        self.text = _plain(text)
        self.joined = re.sub(r"\s+", "", self.text)
        self.tokens = _tokens(self.text)

    def has(self, part, source):
        """Whether it says a part of another text: each label on its own is enough, of words more than half."""
        labels = [t for t in part if t.kind == "label" and t.beside]
        if labels:
            return any(self.label(t) for t in labels)
        words = [t for t in part if t.kind == "word"]
        runs = _han_runs([t for t in part if t.kind == "han"])
        said = sum(map(self.word, words)) + sum(self._run(run, source) for run in runs)
        return 2 * said > len(words) + len(runs)

    def word(self, token):
        return any(t.key == token.key and (t.beside & token.beside or not token.beside) for t in self.tokens if t.kind == "word")

    def label(self, token):
        return any(t.key == token.key and t.beside & token.beside for t in self.tokens if t.kind == "label")

    def other(self, token):
        """Its labels that say another thing of what the label says (pH 4 for pH 7)."""
        return [t for t in self.tokens if t.kind == "label" and t.key != token.key and t.beside & token.beside]

    def _run(self, run, source):
        """冬 of 冬季 is said with a character beside it; a longer run by itself."""
        text = source[run[0].start:run[-1].end]
        if len(run) > 1:
            return re.sub(r"\s+", "", text) in self.joined
        before, after = source[:run[0].start].rstrip()[-1:], source[run[0].end:].lstrip()[:1]
        return any(len(pair) == 2 and re.fullmatch(rf"[{HAN}{_KANA}]{{2}}", pair) and pair in self.joined
                   for pair in (before + text, text + after))


def _han_runs(tokens):
    runs = []
    for token in tokens:
        if runs and runs[-1][-1].end == token.start:
            runs[-1].append(token)
        else:
            runs.append([token])
    return runs


class _Table:
    """A table passage with its own caption, its column heads and its rows of numbers."""

    def __init__(self, cid, text, captions):
        self.cid, self.captions = cid, [chunk for chunk, _name, _said in captions]
        self.name = " ".join(captions[0][1].split()) if captions else None
        self.label = _label(self.name) if captions else None
        bodies = [_plain(said).strip(" .:-|*_") for _chunk, _name, said in captions]
        self.title = " \n".join(_TITLE_END.split(body, 1)[0] for body in bodies)
        self.caption = " \n".join(bodies)
        self.said = _Said(self.caption + "\n" + _plain(text))
        lines = [list(map(clean, line)) for line in table_cells(text)]
        width = len(lines[0]) if lines else 0
        first = 1
        while first < len(lines) and _head_goes_on(lines[first]):
            first += 1
        heads = [" ".join(line[c] for line in lines[:first] if c < len(line) and line[c]) for c in range(width)]
        self.columns, self.units = map(list, zip(*map(_unit_apart, heads))) if heads else ([], [])
        self.cells = [line for line in lines[first:] if len(line) == width]
        self.rows, self.row_units = map(list, zip(*(_unit_apart(line[0]) for line in self.cells))) if self.cells else ([], [])

    def unit(self, r, c):
        """The unit of a cell: its own %, its column's, the one a units column gives, its row's, a % of the caption."""
        if "%" in _plain(self.cells[r][c]):
            return "%"
        listed = next((self.cells[r][n] for n, head in enumerate(self.columns)
                       if n != c and re.fullmatch(r"units?|单位|単位", head.strip(), re.I)), None)
        unit = self.units[c] or listed or self.row_units[r]
        if key := _unit_key(unit):
            return key
        return "%" if any("%" in _plain(text) for text in (self.columns[c], self.rows[r], self.title)) else None

    def number(self, r, c):
        return _number(self.cells[r][c]) if c else None

    def shown(self, r, c):
        return self.cells[r][c] + ("%" if self.unit(r, c) == "%" and "%" not in _plain(self.cells[r][c]) else "")


def _head_goes_on(line):
    """Whether a line under the head is more of it: words in several cells, no number; a row's name begins no such line
    unless every cell is words (of models | of crops | error)."""
    said = [cell for cell in line if cell]
    if len(said) < 2 or any(_number(cell) is not None for cell in said):
        return False
    return not line[0] or not any(re.search(r"\d", cell) or not re.search(r"\w", cell) for cell in said)


def _unit_apart(head):
    """A head and its unit: DOC (mg/L), COD/(mg·L^-1), 去除率/%. A bracket with a plain number (pH 7) is no unit."""
    found = re.search(r"\s*/?\s*[(\[（]([^()\[\]（）]+)[)\]）]\s*$|\s*/\s*([%％])\s*$", head)
    unit = found and (found[1] or found[2])
    if not found or not found.start() or re.search(r"\d", unit) and not re.search(r"[/^·%]", unit):
        return head, None
    return head[:found.start()], unit


def _same(one, other):
    return " ".join(_plain(one).casefold().split()) == " ".join(_plain(other).casefold().split())


def _captions(rows, i, step):
    """The caption right above or below table i: [(chunk id, "Table 3", what it says)], in both languages when the
    paper gives it twice."""
    def text(n):
        return str(rows[n].get("text") or "") if 0 <= n < len(rows) and rows[n].get("block_type") != "table" else ""

    found, at = [], i + step
    while (caption := _caption(text(at))) and (not found or _label(caption[0]) == _label(found[0][1])):
        found.append((rows[at]["chunk_id"], *caption))
        at += step
    if not found and step < 0 and text(i - 1) and LABEL.fullmatch(label := text(i - 2).strip(" *_#>.:\n")):
        # COMPATIBILITY (兼容): papers converted by earlier versions can have "Table 2" in a passage before its caption.
        found.append((rows[i - 1]["chunk_id"], label, text(i - 1)))
    return tuple(found[::step]) or None


def _label(name):
    return LABEL.match(name)[1].upper()


def _caption(text):
    """("Table 3", what the caption says) of a passage that begins as a caption, or has the label on a line of its own."""
    for n, line in enumerate(text.splitlines()):
        bare = line.strip(" *_#>")
        found = LABEL.match(bare)
        rest = bare[found.end():] if found else ""
        if found and not _PROSE.match(rest) and (not n or not rest.strip(" .:")):
            return found[0], "\n".join([rest, *text.splitlines()[n + 1:]])
    return None


def _tables(rows):
    at = [i for i, row in enumerate(rows) if row.get("block_type") == "table"]
    own = own_captions([(_captions(rows, i, -1), _captions(rows, i, 1)) for i in at])
    return [_Table(rows[i]["chunk_id"], str(rows[i].get("text") or ""), captions or ()) for i, captions in zip(at, own)]


class _Condition(NamedTuple):
    part: list           # the tokens of this table's caption or head that say it
    text: str            # the text they stand in
    others: list         # (tokens, text) the other table says in their place
    besides: list        # where else the two differ: ((tokens, text) of this table, (tokens, text) of the other)
    shown: str


def _conditions(one, other, c, d):
    """The conditions table `one` states and table `other` does not, for the same column of both (c, d)."""
    same_heads = len(one.columns) == len(other.columns) and all(map(_same, one.columns[1:], other.columns[1:]))
    titles = one.title, other.title
    if _same(*titles):                                                  # the notes under two equal titles may differ
        titles = one.caption, other.caption
    for text, against, alike in ((*titles, same_heads), (_plain(one.columns[c]), _plain(other.columns[d]), True)):
        mine, theirs = _tokens(text), _tokens(against)
        steps = SequenceMatcher(None, [t.key for t in mine], [t.key for t in theirs], autojunk=False).get_opcodes()
        shared = sum(j - i for step, i, j, _k, _l in steps if step == "equal")
        close = 2 * shared >= len(mine) and bool(shared)
        parts = [(mine[i:j], theirs[k:l]) for step, i, j, k, l in steps if step != "equal" and j > i]
        for part, instead in parts:
            labels = [t for t in part if t.kind == "label" and t.beside]
            rest = [t for t in part if t.kind != "label"]
            if labels:
                candidates = [([t], [([o], against) for o in theirs if o.kind == "label" and o.beside & t.beside and o.key != t.key
                                     and not any(o.key == m.key and o.beside & m.beside for m in mine)]) for t in labels]
            else:
                candidates = [([t for t in rest if not (t.kind == "word" and other.said.word(t))],
                               [(instead, against)] if instead and not any(t.kind == "label" for t in instead) else [])]
            for tokens, others in candidates:
                if not tokens or other.said.has(tokens, text) or any(one.said.has(o, t) for o, t in others):
                    continue
                if others and not (close or alike):
                    continue
                if not others:
                    # The other table leaves it open: the rest of the captions must say the same thing.
                    if len(parts) > 1 or not (close or alike):
                        continue
                    if not close and instead:
                        others = [(instead, against)]
                besides = [((p, text), (i, against)) for p, i in parts if i and p is not part]
                yield _Condition(tokens, text, others, besides, _shown(tokens, text))


def _shown(tokens, text):
    """A condition as its caption writes it, a label with the word it stands beside."""
    start, end = tokens[0].start, tokens[-1].end
    if len(tokens) == 1 and tokens[0].kind != "word":
        near = [t for t in _tokens(text) if t.key in tokens[0].beside or tokens[0].kind == "han" and t.kind == "han"]
        before = next((t for t in near if t.end <= start and _BESIDE.fullmatch(text[t.end:start])), None)
        after = next((t for t in near if t.start >= end and _BESIDE.fullmatch(text[end:t.start])), None)
        if before and tokens[0].kind == "label":
            start = before.start
        elif after:
            end = after.end
        elif before:
            start = before.start
    return " ".join((text[start:end] + re.match(r"\w*", text[end:])[0] if tokens[0].kind == "word" else text[start:end]).split())


class _Comparison:
    """What a comparison says: all of it, the setting every number of it stands under, and each group."""

    def __init__(self, entry):
        self.groups = [str(group) for group in entry.get("groups") or [] if str(group).strip()]
        self.setting = _Said("\n".join(str(entry.get(key) or "") for key in _SETTING))
        self.each = list(map(_Said, self.groups))
        self.whole = _Said("\n".join([self.setting.text, str(entry.get("applicability") or ""), *self.groups]))
        self.in_condition = {value.number for value in _values(entry.get("condition"))}
        self.statements = [*self.groups, *(part for key in _STATEMENTS for part in SENTENCE_END.split(str(entry.get(key) or "")))]

    def is_group(self, name):
        return any(_same(name, group) for group in self.groups)

    def under(self, part, text):
        """Whether all of it stands under a condition: the setting says it, or every group does."""
        return self.setting.has(part, text) or bool(self.each) and all(group.has(part, text) for group in self.each)

    def speaks_of_another(self, name, twin):
        """Whether it speaks of another one of what two names both say with a number (top-50, not top-5)."""
        one = _Said(twin)
        return any(t.kind == "label" and t.beside and one.label(t) and self.whole.other(t) and not self.whole.label(t)
                   for t in _tokens(_plain(name)))


def _named(table, local, comparison):
    """(rows, columns) of a table a statement names, or the comparison does when the statement names none. The one
    column of numbers a table has needs no name."""
    corner = {t.key for t in _tokens(_plain(table.columns[0])) if t.kind != "label"}

    def numbered(names, said):
        """Those named by a number or a letter that is said with the head of the first column (period 3)."""
        for n, name in names.items():
            tokens = _tokens(_plain(name))
            if corner and len(tokens) == 1 and tokens[0].kind == "label" and said.label(tokens[0]._replace(beside=corner)):
                yield n

    def rows(said):
        names = dict(enumerate(table.rows))
        found = named_rows(said.text, {n: _plain(name) for n, name in names.items()})
        return {n for n in found if _nameable(names[n], said) or comparison.is_group(names[n])} | {*numbered(names, said)}

    def columns(said):
        names = dict(enumerate(table.columns[1:], 1))
        found = named_columns(said.text, [_plain(head) for head in table.columns])
        return {n for n in found if _nameable(names[n], said)} | {*numbered(names, said)}

    counted = {c for r in range(len(table.cells)) for c in range(1, len(table.columns)) if table.number(r, c) is not None}
    return (rows(local) or rows(comparison.whole),
            columns(local) or columns(comparison.whole) or (counted if len(counted) == 1 else set()))


def _nameable(name, said):
    """A name of one letter or of digits alone is found in any text, and one of two letters (As, pH) is read as written."""
    name = _plain(name).strip()
    bare = re.sub(r"[\W_]", "", name)
    if len(bare) < 2 and not re.search(f"[{HAN}]", bare) or bare.isdigit():
        return False
    return len(bare) > 2 or name in said.text


def _places(table, value, local, comparison):
    """The cells of a table that hold a value in a row and a column the comparison names. A row or a column it names
    in other words (dissolved organic carbon for DOC) is taken too when the value has digits enough to stand in one
    place only."""
    held = [(r, c) for r, line in enumerate(table.cells) for c in range(1, len(line))
            if (number := table.number(r, c)) is not None and value.equals(number)]
    if not held:
        return
    rows, columns = _named(table, local, comparison)
    sure = len(re.sub(r"[.,]", "", value.written).lstrip("0")) >= 3
    for r, c in held:
        if _clash(value.unit, _certain(table.unit(r, c))) or rows and r not in rows or columns and c not in columns:
            continue
        alone = sum(place[0] == r if rows else place[1] == c for place in held) == 1
        if rows and columns or (rows or columns) and sure and alone:
            yield r, c


def _twin(one, other, r, c):
    """The cell (row, column) of table `one` in the row and column a cell of table `other` stands in, or None when the
    name of either stands in a table not at all or more than once. A column head may differ in what it says of the
    condition (DOC, pH 7 and DOC, pH 4) when no head is the same."""
    if not re.search(r"\w", other.rows[r]) or not re.search(r"\w", other.columns[c]):
        return None
    rows = [[n for n, name in enumerate(table.rows) if _same(name, other.rows[r])] for table in (one, other)]
    columns = [[n for n in range(1, len(table.columns)) if _same(table.columns[n], other.columns[c])] for table in (one, other)]
    columns[0] = columns[0] or [n for n in range(1, len(one.columns)) if _same_but_a_number(one.columns[n], other.columns[c])]
    return (rows[0][0], columns[0][0]) if all(len(found) == 1 for found in rows + columns) else None


def _same_but_a_number(one, other):
    """Whether two heads differ in a number of the same thing only."""
    mine, theirs = _tokens(_plain(one)), _tokens(_plain(other))
    return len(mine) == len(theirs) and len(mine) > 1 and all(
        a.key == b.key or a.kind == b.kind == "label" and a.beside & b.beside for a, b in zip(mine, theirs))


def _stated_under(condition, local, comparison):
    """Whether a statement stands under a condition: it says it itself, or the comparison does and neither says the
    other table's. A comparison that speaks of the other table where the two differ besides (its effluent, not this
    one's influent) is about that table."""
    def other(said):
        return any(said.has(*part) for part in condition.others)

    whole = comparison.whole
    if other(local) or any(whole.has(*theirs) and not whole.has(*mine) for mine, theirs in condition.besides):
        return False
    return (local.has(condition.part, condition.text)
            or comparison.under(condition.part, condition.text) and not other(whole))


def _given_by_text(value, number, condition, prose):
    """Whether a sentence of the paper gives the value under the condition. One that also has the number the table
    gives there lists several results and says nothing of which is which."""
    for sentence in (sentence for text in prose if value.written in text for sentence in SENTENCE_END.split(text)):
        given = {other.number for other in _values(sentence)}
        if value.number in given and abs(number) not in given:
            said = _Said(sentence)
            if said.has(condition.part, condition.text) and not any(said.has(*other) for other in condition.others):
                return True
    return False


def misplaced_numbers(entry, rows):
    """(what the comparison says, what the tables say, [chunk ids]) of each number of a comparison that stands under
    another condition than the one it states; rows are the paper's passages in order."""
    tables = [table for table in _tables(rows) if table.cells]
    if sum(table.name is not None for table in tables) < 2:
        return
    comparison = _Comparison(entry)
    captions = {chunk for table in tables for chunk in table.captions}
    prose = [_plain(row.get("text")) for row in rows if row.get("block_type") != "table" and row["chunk_id"] not in captions]
    seen = set()
    for text in comparison.statements:
        local, values = _Said(text), _values(text)
        for value in values:
            if value.number in comparison.in_condition:
                continue
            found = [_conflict(value, values, table, cell, tables, local, comparison, prose)
                     for table in tables for cell in _places(table, value, local, comparison)]
            if not found or None in found:                              # a table has it where the comparison says
                continue
            condition, one, twin, other, cell = found[0]
            if (other.cid, cell) in seen:
                continue
            seen.add((other.cid, cell))
            percent = "%" if "%" in (value.unit, other.unit(*cell)) else ""
            yield (f"{condition.shown} · {value.written}{percent}",
                   f"{one.rows[twin[0]]} · {one.columns[twin[1]]} · {condition.shown} · "
                   f"{one.shown(*twin)} ({one.name}, {one.cid}) / {other.shown(*cell)} ({other.name}, {other.cid})",
                   [one.cid, *one.captions, other.cid, *other.captions])


def _conflict(value, values, other, cell, tables, local, comparison, prose):
    """(condition, table, cell of it, other, cell) when the comparison states the condition of another table for a value
    that stands in this cell of table `other`; None when the value may stand there. values are all of the statement's:
    one that has both tables' numbers sets them against each other."""
    for one in tables if other.name else ():
        twin = None if one.name is None or one.label == other.label else _twin(one, other, *cell)
        number = one.number(*twin) if twin else None
        if (number is None or any(given.equals(number) for given in values) or _clash(one.unit(*twin), other.unit(*cell))
                or comparison.speaks_of_another(other.rows[cell[0]], one.rows[twin[0]])
                or comparison.speaks_of_another(other.columns[cell[1]], one.columns[twin[1]])):
            continue
        for condition in _conditions(one, other, twin[1], cell[1]):
            if _stated_under(condition, local, comparison) and not _given_by_text(value, number, condition, prose):
                return condition, one, twin, other, cell
    return None
