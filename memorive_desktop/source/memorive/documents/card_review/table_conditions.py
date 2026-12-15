"""Whether a number of a comparison stands under the condition the comparison states: two tables of the paper hold the
same row and column, one under that condition, and the number is the other's (10-crop testing with the single-model
table's error, pH 7 with the pH 4 table's DOC). comparison_checks.check_tables asks it for each comparison a card
review checks; it reads the paper's passages, calls no model and only reports, so the card keeps its numbers.

There is no list of conditions. What tells two tables apart is what one caption (or column head) says and the other
table says nowhere: a word or a run of words (winter, 冬季, without PAC), or a number, a letter or a charge with what stands beside
it (pH 7, 25 °C, River A, ESI(−)), since 7 alone says nothing. The other table may say another thing in that place
(pH 4) or leave it open. A number is reported only when every table that has it in a row and column the comparison
names is such a table; it is not when the comparison says both conditions and gives the number under the right one, when
it gives both numbers and leaves this one's condition unsaid, when it states a range the other table lies in, when both
tables have the same number there, or when the text gives the number under the stated condition.

What cannot be seen this way is left alone: a condition the card and the caption call by different names (neutral and
pH 7, negative ions and ESI(−)), one no caption or head states, tables without a "Table 3" / "表 3" caption beside
them, a row or a column the two tables name differently, and two conditions mixed up within one table or one sentence.
"""
from __future__ import annotations

import re
from decimal import Decimal
from difflib import SequenceMatcher
from typing import NamedTuple

from memorive.documents.processing.chinese_structure import HAN
from memorive.documents.processing.table_words import (
    APART, LABEL, NOT, SENTENCE_END, Said, clean, named_columns, named_rows, own_captions, plain, shown_as, stated, tokens_of)

_STATEMENTS = ("scale", "applicability")                               # where a comparison gives numbers, with its groups
_SETTING = ("object", "condition", "scale", "time", "scenario")           # where it says what all of them stand under

_POWER = re.compile(r"(\d+(?:\.\d+)?)\s*[×x]\s*10\s*\^?\s*(-?[1-9]\d?)(?![\d.])")
_SPREAD = re.compile(r"(?:±|\+/-)\s*\d+(?:\.\d+)?")
_GLUED_UNIT = re.compile(r"(?<![\w.-])(\d+\.\d+|\d+(?=[A-Za-zμ]{1,4}[/·]))(?=[A-Za-zμ])")
_CELL = re.compile(r"([-+]?\d+(?:,\d{3})*(?:\.\d+)?)\s*±?\s*(?:\([^()]*\))?\D*")
_SHARE = re.compile(r"(?<!\d)(?<!\d )%")                              # a unit: Share (%), and not 2% salinity
# What stands after a number and can be its unit: mg/L, g L-1, °C.
_UNIT_AFTER = re.compile(r"\s*([°A-Za-zμ][^\s,;()。，；]*(?:\s+[A-Za-zμ]+\^?-\d)*)")

# A passage that goes on as a sentence after its "Table 3" is no caption.
_PROSE = re.compile(r"\s+[a-z]{2}|\s*(?:显示|列出|给出|表明|说明|可见|可以|中|[はにのをで])")
_TITLE_END = re.compile(r"(?:(?<=\w{3})(?<![Ff]ig)(?<![Rr]ef)|(?<=[)\]%]))\.(?:\s+(?=[^a-z\s])|\s*$)|。")


def table_cells(text):
    """The cells of each row of a markdown table, the line under its head left out."""
    return [[cell.strip() for cell in line.strip().strip("|").split("|")]
            for line in text.splitlines() if line.strip().startswith("|")
            and not re.fullmatch(r"[\s|:-]+", line)]


def _figures(text):
    """A text with its numbers as stated() reads them: no spread after ±, 1.2 × 10^-3 written out, 3.87mg/L apart."""
    text = _SPREAD.sub(" ", plain(text))
    text = _POWER.sub(lambda m: format(Decimal(m[1]).scaleb(int(m[2])), "f"), text)
    return _GLUED_UNIT.sub(r"\1 ", text)


def _number(cell):
    """The one number of a cell, without its spread, unit or footnote; None for a range, a name or an empty cell."""
    found = _CELL.fullmatch(re.sub(r"(?<=\d) (?=\d{3}(?!\d))", "", _figures(clean(cell))).strip())
    return Decimal(found[1].replace(",", "")) if found else None


def _unit_key(unit):
    """A unit to compare by: mg·L^-1, mg L-1 and mg/L are one. None for a dash."""
    text = re.sub(r"[\s.·∙]*([a-zμ]+)\^?-(\d)", lambda m: "/" + m[1] + m[2].replace("1", ""), plain(unit).casefold())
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


class _Table:
    """A table passage with its own caption, its column heads and its rows of numbers."""

    def __init__(self, cid, text, captions):
        self.cid, self.captions = cid, [chunk for chunk, _name, _said in captions]
        self.name = " ".join(captions[0][1].split()) if captions else None
        self.label = _label(self.name) if captions else None
        bodies = [plain(said).strip(" .:-|*_") for _chunk, _name, said in captions]
        self.title = APART.join(_TITLE_END.split(body, 1)[0] for body in bodies)
        self.caption = APART.join(bodies)
        self.said = Said(self.caption + "\n" + plain(text))
        lines = [list(map(clean, line)) for line in table_cells(text)]
        width = len(lines[0]) if lines else 0
        first = 1
        while first < len(lines) and _head_goes_on(lines[first]):
            first += 1
        heads = [" ".join(line[c] for line in lines[:first] if c < len(line) and line[c]) for c in range(width)]
        self.columns, self.units = map(list, zip(*map(_unit_apart, heads))) if heads else ([], [])
        self.cells = [line for line in lines[first:] if len(line) == width]
        self.numbers = [list(map(_number, line)) for line in self.cells]
        self.rows, self.row_units = map(list, zip(*(_unit_apart(line[0]) for line in self.cells))) if self.cells else ([], [])

    def unit(self, r, c):
        """The unit of a cell: its own %, its column's, the one a units column gives, its row's, a % of the caption."""
        if "%" in plain(self.cells[r][c]):
            return "%"
        listed = next((self.cells[r][n] for n, head in enumerate(self.columns)
                       if n != c and re.fullmatch(r"units?|单位|単位", head.strip(), re.I)), None)
        unit = self.units[c] or listed or self.row_units[r]
        if key := _unit_key(unit):
            return key
        return "%" if any(_SHARE.search(plain(text)) for text in (self.columns[c], self.rows[r], self.title)) else None

    def shown(self, r, c):
        return self.cells[r][c] + ("%" if self.unit(r, c) == "%" and "%" not in plain(self.cells[r][c]) else "")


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
    return " ".join(plain(one).casefold().split()) == " ".join(plain(other).casefold().split())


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
    for text, against, alike in ((*titles, same_heads), (plain(one.columns[c]), plain(other.columns[d]), True)):
        mine, theirs = tokens_of(text), tokens_of(against)
        steps = SequenceMatcher(None, [t.key for t in mine], [t.key for t in theirs], autojunk=False).get_opcodes()
        shared = sum(j - i for step, i, j, _k, _l in steps if step == "equal")
        close = 2 * shared >= len(mine)
        parts = [(mine[i:j], theirs[k:l]) for step, i, j, k, l in steps if step != "equal" and j > i]
        for part, instead in parts:
            labels = [t for t in part if t.kind == "label" and t.beside]
            # PAC alone is no condition where the other table is without it: "in the absence of PAC" has the word too.
            # Filtered is one beside unfiltered.
            rest = [t for t in part if t.kind != "label" and not any(
                o.key == NOT + t.key and not against[o.start:].lower().startswith("un") for o in theirs)]
            if labels:
                candidates = [([t], [([o], against) for o in theirs if o.kind == "label" and o.beside & t.beside and o.key != t.key
                                     and not any(o.key == m.key and o.beside & m.beside for m in mine)]) for t in labels]
            else:
                candidates = [(other.said.unsaid(rest, text),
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
                # What only the other table says, so that one word of it speaks of that table.
                others = [(one.said.unsaid(o, t), t) for o, t in others]
                besides = [((p, text), (one.said.unsaid(i, against), against)) for p, i in parts if i and p is not part]
                yield _Condition(tokens, text, others, besides, shown_as(tokens, text))


class _Comparison:
    """What a comparison says: all of it, the setting every number of it stands under, and each group."""

    def __init__(self, entry):
        self.groups = [str(group) for group in entry.get("groups") or [] if str(group).strip()]
        self.setting = Said(APART.join(str(entry.get(key) or "") for key in _SETTING))
        self.each = list(map(Said, self.groups))
        self.whole = Said(APART.join([self.setting.text, str(entry.get("applicability") or ""), *self.groups]))
        self.in_condition = {value.number for value in _values(entry.get("condition"))}
        self.statements = [(Said(text), _values(text)) for text in [
            *self.groups, *(part for key in _STATEMENTS for part in SENTENCE_END.split(str(entry.get(key) or "")))]]

    def is_group(self, name):
        return any(_same(name, group) for group in self.groups)

    def under(self, part, text):
        """Whether all of it stands under a condition: the setting says it, or every group does."""
        return self.setting.has(part, text) or bool(self.each) and all(group.has(part, text) for group in self.each)

    def gives(self, number):
        return any(value.equals(number) for _said, values in self.statements for value in values)

    def speaks_of_another(self, name, twin):
        """Whether it speaks of another one of what two names both say with a number (top-50, not top-5)."""
        one = Said(twin)
        return any(t.kind == "label" and one.label(t) and self.whole.other(t) and not self.whole.label(t)
                   for t in tokens_of(plain(name)))


def _named(table, local, comparison):
    """(rows, columns) of a table a statement names, or the comparison does when the statement names none. The one
    column of numbers a table has needs no name."""
    corner = {t.key for t in tokens_of(plain(table.columns[0])) if t.kind != "label"}

    def numbered(names, said):
        """Those named by a number or a letter that is said with the head of the first column (period 3)."""
        for n, name in names.items():
            tokens = tokens_of(plain(name))
            if len(tokens) == 1 and tokens[0].kind == "label" and said.label(tokens[0]._replace(beside=corner)):
                yield n

    def rows(said):
        names = dict(enumerate(table.rows))
        found = named_rows(said.text, {n: plain(name) for n, name in names.items()})
        return {n for n in found if _nameable(names[n], said) or comparison.is_group(names[n])} | {*numbered(names, said)}

    def columns(said):
        names = dict(enumerate(table.columns[1:], 1))
        found = named_columns(said.text, [plain(head) for head in table.columns])
        return {n for n in found if _nameable(names[n], said)} | {*numbered(names, said)}

    counted = {c for line in table.numbers for c, number in enumerate(line) if c and number is not None}
    return (rows(local) or rows(comparison.whole),
            columns(local) or columns(comparison.whole) or (counted if len(counted) == 1 else set()))


def _nameable(name, said):
    """A name of one letter or of digits alone is found in any text, and one of two letters (As, pH) is read as written."""
    name = plain(name).strip()
    bare = re.sub(r"[\W_]", "", name)
    if len(bare) < 2 and not re.search(f"[{HAN}]", bare) or bare.isdigit():
        return False
    return len(bare) > 2 or name in said.text


def _places(table, value, local, comparison):
    """The cells of a table that hold a value in a row and a column the comparison names. A row or a column it names
    in other words (dissolved organic carbon for DOC) is taken too when the value has digits enough to stand in one
    place only."""
    held = [(r, c) for r, line in enumerate(table.numbers) for c, number in enumerate(line)
            if c and number is not None and value.equals(number)]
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
    mine, theirs = tokens_of(plain(one)), tokens_of(plain(other))
    return len(mine) == len(theirs) and len(mine) > 1 and all(
        a.key == b.key or a.kind == b.kind == "label" and a.beside & b.beside for a, b in zip(mine, theirs))


def _of_the_other(said, condition):
    """Whether a text speaks of the other table: in its words, or by denying the condition."""
    return any(said.mentions(*part) for part in condition.others) or said.denies(condition.part, condition.text)


def _stated_under(condition, local, comparison):
    """Whether a statement stands under a condition: it says it itself, or the comparison does and neither says the
    other table's. It does not when the setting is the other table's, which the statement then only sets against this
    one (2.45 at pH 7, less than at pH 4), when the setting is a range the other table lies in, or when the comparison
    speaks of the other table where the two differ besides (its effluent, not this one's influent)."""
    setting, whole, part = comparison.setting, comparison.whole, (condition.part, condition.text)
    if (_of_the_other(local, condition) or _of_the_other(setting, condition) and not setting.has(*part)
            or any(whole.mentions(*theirs) and not whole.has(*mine) for mine, theirs in condition.besides)):
        return False
    return local.has(*part) or comparison.under(*part) and not _of_the_other(whole, condition) and not any(
        setting.covers(token) for tokens, _text in condition.others for token in tokens)


def _given_by_text(value, number, condition, prose):
    """Whether a sentence of the paper gives the value under the condition. One that also has the number the table
    gives there lists several results and says nothing of which is which."""
    for sentence in (sentence for text in prose if value.written in text for sentence in SENTENCE_END.split(text)):
        given = {other.number for other in _values(sentence)}
        if value.number in given and abs(number) not in given:
            said = Said(sentence)
            if said.has(condition.part, condition.text) and not _of_the_other(said, condition):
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
    prose = [plain(row.get("text")) for row in rows if row.get("block_type") != "table" and row["chunk_id"] not in captions]
    seen = set()
    for local, values in comparison.statements:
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
    one that has both tables' numbers sets them against each other, and so does a comparison that gives the right
    number elsewhere and this one without naming the condition."""
    for one in tables if other.name else ():
        twin = None if one.name is None or one.label == other.label else _twin(one, other, *cell)
        number = one.numbers[twin[0]][twin[1]] if twin else None
        if (number is None or any(given.equals(number) for given in values) or _clash(one.unit(*twin), other.unit(*cell))
                or comparison.speaks_of_another(other.rows[cell[0]], one.rows[twin[0]])
                or comparison.speaks_of_another(other.columns[cell[1]], one.columns[twin[1]])):
            continue
        for condition in _conditions(one, other, twin[1], cell[1]):
            if comparison.gives(number) and not local.has(condition.part, condition.text):
                continue
            if _stated_under(condition, local, comparison) and not _given_by_text(value, number, condition, prose):
                return condition, one, twin, other, cell
    return None
