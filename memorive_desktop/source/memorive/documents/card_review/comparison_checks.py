"""Narrow checks on the evidence of a comparison. Never replace the published numbers."""
from decimal import Decimal
import json
import re

from .problems import Problem

_PERCENT = re.compile(r"(?<![\d.])([+−-]?\d+(?:\.\d+)?)\s*%")
_CONDITION = re.compile(r"\b\d+[- ](?:crop|shot|fold|view)s?\b", re.I)
_NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+)?%?(?!\w)")


def _cells(text):
    return [[cell.strip() for cell in line.strip().strip("|").split("|")]
            for line in text.splitlines() if line.strip().startswith("|")
            and not re.fullmatch(r"[\s|:-]+", line)]


def _delta(cells, groups):
    """Only explicit base and delta columns. Give all three rounded values half a unit of latitude."""
    if not cells or len(cells[0]) < 3:
        return
    width = len(cells[0])
    rows = [r for r in cells if len(r) == width]
    bases = [r for r in rows if r[-1].casefold() in {"base", "baseline"}]
    if len(bases) != 1 or not _PERCENT.fullmatch(bases[0][-2]):
        return
    base = bases[0]
    label = " ".join(r[-1].casefold() for r in rows[:rows.index(base)]).strip()
    if label not in {"compared to base", "compared to baseline", "difference", "delta", "δ", "δ (pp)"}:
        return
    for row in rows[rows.index(base) + 1:]:
        value, diff = row[-2:]
        if not (_PERCENT.fullmatch(value) and _PERCENT.fullmatch(diff)):
            continue
        if not any({value, diff} <= {m[0] for m in _PERCENT.finditer(g)} for g in groups):
            continue
        a, b, d = [Decimal(s[:-1].replace("−", "-")) for s in (value, base[-2], diff)]
        rounding = sum(Decimal(1).scaleb(x.as_tuple().exponent) for x in (a, b, d)) / 2
        if abs(a - b - d) > rounding:
            return diff, f"{value} − {base[-2]} = {a-b} pp"


def _mixed(entry, tables):
    """A number copied from a different table under the same row and metric, with one global condition."""
    conditions = _CONDITION.findall(str(entry.get("condition", "")))
    if len(conditions) != 1:
        return
    condition = conditions[0].casefold()
    claim = str(entry.get("applicability", ""))
    values = {m[1] for m in _PERCENT.finditer(claim)}
    if len(values) != 1:
        return
    groups = {str(g).strip().casefold() for g in entry.get("groups") or []}
    bindings = {}
    for section, cid, caption, heading, cells in tables:
        if not section or not cells or "%" not in heading:
            continue
        for row in cells[1:]:
            if len(row) != len(cells[0]) or row[0].casefold() not in groups:
                continue
            for field, number in zip(cells[0][1:], row[1:]):
                metric = field.split()[0].casefold() if field else ""
                if (not metric or not re.search(r"(?<!\w)" + re.escape(metric) + r"(?!\w)", claim, re.I)
                        or not re.fullmatch(r"\d+(?:\.\d+)?%?", number)):
                    continue
                key = section, row[0], field.casefold()
                matches = condition in _CONDITION.findall(heading.casefold())
                bindings.setdefault(key, []).append((matches, number.rstrip("%"), cid, caption))
    for (_section, group, field), pairs in bindings.items():
        under = [(number, cid, cap) for match, number, cid, cap in pairs if match]
        elsewhere = [(number, cid, cap) for match, number, cid, cap in pairs if not match and number in values]
        if len(under) == len(elsewhere) == 1 and Decimal(under[0][0]) != Decimal(elsewhere[0][0]):
            (a, first, first_cap), (b, second, second_cap) = under[0], elsewhere[0]
            return (f"{condition} · {b}%", f"{group} · {field} · {condition} · {a}% ({first}) / {b}% ({second})",
                    [first, first_cap, second, second_cap])


def check_tables(entry, subject, rows):
    """Compare only tables made visible to this subject. A discrepancy is a review flag, never an edit."""
    tables = []
    groups = [str(g) for g in entry.get("groups") or []]
    anchors = {a["chunk_id"] for a in entry.get("anchors") or [] if isinstance(a, dict) and "chunk_id" in a}
    for i, row in enumerate(rows):
        cid = row["chunk_id"]
        if row.get("block_type") != "table" or cid not in subject.chunk_ids:
            continue
        cells = _cells(row.get("text") or "")
        if cid in anchors and (difference := _delta(cells, groups)):
            yield _flag(subject.location, "R3", *difference, [cid])
        # A caption after the table, as emitted by the PDF converter.
        if i + 1 < len(rows):
            caption = rows[i + 1]
            text = str(caption.get("text") or "")
            if caption["chunk_id"] in subject.chunk_ids and re.match(r"Table\s+\d+", text, re.I):
                tables.append((row.get("section_path"), cid, caption["chunk_id"], text, cells))
    if conflict := _mixed(entry, tables):
        yield _flag(subject.location, "R5", *conflict)


def _flag(location, rule, stated, checked, sources):
    return Problem("transcription", "warn", rule, location, f"{stated} ≠ {checked}", "comparison_context",
                   sources[0], json.dumps(dict(stated=stated, checked=checked, chunk_ids=sources),
                                          ensure_ascii=False))


def definition(entry, subject, rows):
    """For a missing condition, try one short paragraph next to a cited table in the same section."""
    condition = str(entry.get("condition") or "").casefold()
    terms = set(re.findall(r"[a-z]{4,}|[\u3400-\u9fff]{2,}", condition))
    known = " ".join(r.get("text") or "" for r in rows if r["chunk_id"] in subject.chunk_ids)
    missing = set(_NUMBER.findall(condition)) - set(_NUMBER.findall(known.casefold()))
    if not missing:
        return
    for i, table in enumerate(rows):
        if table["chunk_id"] not in subject.chunk_ids or table.get("block_type") != "table" or not table.get("section_path"):
            continue
        for j in (i - 1, i + 1, i - 2, i + 2):
            if not 0 <= j < len(rows):
                continue
            row = rows[j]
            if (row.get("block_type") != "paragraph" or row["chunk_id"] in subject.chunk_ids
                    or row.get("section_path") != table["section_path"]):
                continue
            text = str(row.get("text") or "")
            if (len(text) <= 1800 and missing <= set(_NUMBER.findall(text.casefold()))
                    and any(term in text.casefold() for term in terms)):
                return {"chunk_id": row["chunk_id"], "quote": text, "section_page": str(row["section_path"])}
