"""Narrow checks on the evidence of a comparison: a number from the table of another condition (table_conditions.py), a
difference its table states that does not come out (_delta), and the paragraph that defines a condition the review did
not find (definition). Never replace the published numbers."""
from decimal import Decimal
import json
import re

from .problems import Problem
from .table_conditions import misplaced_numbers, table_cells

_PERCENT = re.compile(r"(?<![\d.])([+−-]?\d+(?:\.\d+)?)\s*%")
_NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+)?%?(?!\w)")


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


def check_tables(entry, subject, rows):
    """A discrepancy with the paper's tables is a review flag, never an edit. A stated difference is worked out again
    in the tables the comparison cites; whose condition a number stands under is asked of every table of the paper."""
    groups = [str(g) for g in entry.get("groups") or []]
    anchors = {a["chunk_id"] for a in entry.get("anchors") or [] if isinstance(a, dict) and "chunk_id" in a}
    for row in rows:
        cid = row["chunk_id"]
        if (row.get("block_type") == "table" and cid in subject.chunk_ids and cid in anchors
                and (difference := _delta(table_cells(row.get("text") or ""), groups))):
            yield _flag(subject.location, "R3", *difference, [cid])
    for conflict in misplaced_numbers(entry, rows):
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
