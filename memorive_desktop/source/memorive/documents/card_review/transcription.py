"""The transcription check of a card: each item against its source, by the rules R1 to R9.
1. Subjects: key_data entries with needs_review, every by_field field and every comparison. An item of a list
   field whose anchors name items (card schema v7) is checked against its own anchors' chunks only
   (item_chunks). A key number and a claim of missing information are checked against the whole paper
   (_whole_paper_scope), a comparison also against the tables that list its groups (_widen_to_tables). A chunk
   right after a table caption comes with the caption and the column heads between (_with_table_heads).
2. One whole-card first review, then a final review that rescans for missed or wrong findings. The anchors
   without a quote are listed in the report as warnings (_quote_gap_problems); a key number's stated lead over
   a cited work that its section's tables contradict is worked out, not asked of the model (_table_lead_conflicts).
3. Quotes checked word for word against the card and chunks; any R1 to R9 violation is FAIL.
The distilling model never checks itself: when both come from one vendor, confidence is low and the
core fields wait for another vendor. A bad reply or failed call raises DecisionError, never PASS.
A card takes two calls (none with nothing to check), six at most with retries.
"""
from __future__ import annotations
from memorive.models.gateway.prompt_cache import policy_first, source_first

import json
import re
from difflib import SequenceMatcher
from functools import partial
from collections import namedtuple
from datetime import datetime
from pathlib import Path

from memorive.documents.card_states import (AutoResult, DecisionError, ReviewDecision, Trigger, Verdict,
                              auto_review)
from memorive.models.gateway.errors import GatewayError
from memorive.models.gateway.prompts import PROMPT_DIR
from memorive.platform.logs import log_reason

from memorive.documents.card_review import report as _report
from memorive.documents.card_review.mechanical import _read_frontmatter
from memorive.documents.card_review.errors import BatchContractExhausted, ChunkStoreError, OwnershipFailClosed
from memorive.documents.card_review import parser as _parser
from memorive.documents.card_review.parser import parse_violations
from memorive.documents.card_review.problems import Problem
from memorive.documents.card_distillation.card import _KEY_DATA_LABELS, anchor_items, item_anchor_positions

# The R1 to R9 prompts: v10 is the full baseline, v13 adds relation precision and counting recall, v17 the
# tables a number or comparison is checked against; the rerun section is only for a bypass_cache round.
_PROMPT_DIR = PROMPT_DIR / "verify"
_PROMPT_BASE_PATH = _PROMPT_DIR / "r1_r9_transcription_v10.md"
_PROMPT_DELTA_PATHS = (
    _PROMPT_DIR / "r1_r9_transcription_v13.md",
    _PROMPT_DIR / "r1_r9_transcription_v14.md",
    _PROMPT_DIR / "r1_r9_transcription_v15.md",
    _PROMPT_DIR / "r1_r9_transcription_v16.md",
    _PROMPT_DIR / "r1_r9_transcription_v17.md",
)
_PROMPT_PATH = _PROMPT_DELTA_PATHS[-1]
_BATCH_INITIAL_PROMPT_PATH = (
    _PROMPT_DIR / "r1_r9_transcription_batch_v1.md"
)
_BATCH_REVIEW_PROMPT_PATH = (
    _PROMPT_DIR / "r1_r9_transcription_batch_review_v1.md"
)
_RECOVERY_START = "<!-- RECOVERY_ONLY_START -->"
_RECOVERY_END = "<!-- RECOVERY_ONLY_END -->"
_VALID_RULES = frozenset(f"R{i}" for i in range(1, 10))
# Core fields (values, conclusions): with the same source they wait for another vendor
_CORE_FIELDS = frozenset({"key_data", "key_results", "author_conclusion"})

NODE04_BATCH_MAX_SOURCE_CHARS = 48_000
NODE04_BATCH_MAX_SUBJECTS = 6
NODE04_BATCH_MAX_ITEMS = 24

# item_chunks: for a list field whose anchors name items, the chunks of each item's own anchors, by item index
# (card.item_anchor_positions, the rule the card's entries are read by); None for any other subject, whose items
# are all checked against chunk_ids. own: for a subject checked against the whole paper (_whole_paper_scope), its
# own anchors' chunks, which every shard of it carries (_partition_batch_subjects); None for any other.
_Subject = namedtuple("_Subject", "location field value_text chunk_ids item_chunks own", defaults=(None, None))


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _load_chunks(card_path: Path) -> list[dict]:
    """The chunk records beside the card, in file order (the paper's order), each with a chunk_id."""
    folder = card_path.parent
    matches = sorted(p for p in folder.glob("*.jsonl") if p.name.startswith("[Chunks]"))
    if not matches:
        raise ChunkStoreError(f"未找到 [Chunks]*.jsonl(卡同目录: {folder})")
    if len(matches) > 1:
        raise ChunkStoreError(f"卡同目录有多个 [Chunks]*.jsonl: {[m.name for m in matches]}")
    rows = []
    try:
        for line in matches[0].read_text(encoding="utf-8").split("\n"):
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            cid = rec.get("chunk_id")
            if isinstance(cid, str) and cid:
                rows.append(rec)
    except (OSError, json.JSONDecodeError) as e:
        raise ChunkStoreError(f"chunk 库不可读 / 解析失败: {matches[0]}({e})") from e
    return rows


def _load_chunk_texts(card_path: Path) -> dict:
    return {rec["chunk_id"]: rec.get("text") or "" for rec in _load_chunks(card_path)}


_KEY_DATA_PARTS = ("value", "unit", "metric", "sample", "stat")
# What a comparison is checked for; a part that says "not given" in the card's language is left out.
_COMPARISON_PARTS = ("object", "condition", "groups", "scale", "time", "scenario", "applicability")
_NOT_GIVEN = frozenset(labels["not_given"].casefold() for labels in _KEY_DATA_LABELS.values())


def _render_value(v, parts=_KEY_DATA_PARTS) -> str:
    if isinstance(v, list):
        return "\n".join(f"- {x}" for x in v)
    if isinstance(v, dict):                      # JSON keeps the field boundaries clear (no value=>70 ambiguity)
        rendered = {
            key: v.get(key)
            for key in parts
            if v.get(key) not in (None, "")
        }
        return json.dumps(rendered, ensure_ascii=False, indent=2)
    return "" if v is None else str(v)


def _comparison_value(entry: dict) -> dict:
    return {key: entry[key] for key in _COMPARISON_PARTS
            if entry.get(key) not in (None, "", []) and str(entry[key]).strip().casefold() not in _NOT_GIVEN}


def _by_field_chunk_ids(anchors):
    """v2 and v3 anchor forms, as in mechanical.py; None for an unknown one (recorded, nothing sent)."""
    if isinstance(anchors, dict):
        cids = anchors.get("chunk_ids")
        if isinstance(cids, list):
            return [c for c in cids if isinstance(c, str) and c]
        if isinstance(anchors.get("chunk_id"), str):
            return [anchors["chunk_id"]]
        return None
    if isinstance(anchors, list):
        out = []
        for el in anchors:
            if isinstance(el, dict) and isinstance(el.get("chunk_id"), str):
                out.append(el["chunk_id"])
            else:
                return None
        return out
    return None


def _item_chunks(value, anchors):
    """The chunks of each item of a list field whose anchors name items; None for any other field (or a list whose
    items do not render one per line)."""
    if not isinstance(value, list) or not isinstance(anchors, list) or all(anchor_items(a) is None for a in anchors):
        return None
    if len(_card_item_texts(_render_value(value))) != len(value):
        return None
    return tuple(
        list(dict.fromkeys(anchors[p]["chunk_id"] for p in item_anchor_positions(anchors, index)[0]
                           if isinstance(anchors[p].get("chunk_id"), str) and anchors[p]["chunk_id"]))
        for index in range(len(value)))


def _item_scope(subject, item_index) -> list:
    """The chunks one item of a subject is checked against."""
    chunks = subject.item_chunks
    if chunks is None or not isinstance(item_index, int) or not 0 <= item_index < len(chunks):
        return list(subject.chunk_ids)
    return list(chunks[item_index])


def _collect_subjects(fm: dict) -> list:
    """Only exact repeats of (location, chunks) are merged."""
    subjects, seen = [], set()

    def add(location, field, value, chunk_ids, item_chunks=None, parts=_KEY_DATA_PARTS):
        key = (location, frozenset(chunk_ids or []))
        if key in seen:
            return
        seen.add(key)
        subjects.append(_Subject(location, field, _render_value(value, parts), list(chunk_ids or []), item_chunks))

    kd = fm.get("key_data")
    if isinstance(kd, list):
        for i, e in enumerate(kd):
            if isinstance(e, dict) and e.get("needs_review") is True:
                cid = e.get("chunk_id")
                add(f"key_data[{i}]", "key_data", e, [cid] if isinstance(cid, str) and cid else [])

    sa = fm.get("source_anchor")
    by_field = sa.get("by_field") if isinstance(sa, dict) else None
    if isinstance(by_field, dict):
        for fname, anchors in by_field.items():
            cids = _by_field_chunk_ids(anchors)
            add(f"by_field.{fname}", fname, fm.get(fname), cids if cids is not None else [],
                _item_chunks(fm.get(fname), anchors))

    # A comparison of a v7 card has its own anchors; one of an older card has none and is checked against the
    # tables of its groups only (_widen_to_tables). A v4 card's single comparison object is not checked.
    cc = fm.get("comparison_context")
    for i, entry in enumerate(cc if isinstance(cc, list) else []):
        value = _comparison_value(entry) if isinstance(entry, dict) else {}
        if value:
            anchors = entry.get("anchors") if isinstance(entry.get("anchors"), list) else []
            add(f"comparison_context[{i}]", "comparison_context", value,
                list(dict.fromkeys(a["chunk_id"] for a in anchors if isinstance(a, dict)
                                   and isinstance(a.get("chunk_id"), str) and a["chunk_id"])), parts=_COMPARISON_PARTS)
    return subjects


def _vendor(model_id) -> str:
    return str(model_id or "").split("-")[0].lower()


def _whole_paper_scope(subjects, chunk_texts):
    """A key number and a claim of missing information are checked against the whole paper. A key number's
    sample, condition or comparator is often given away from its own sentence, in a caption or an earlier
    paragraph: read against its own chunk only, correct numbers were flagged as unsupported and dropped (He 2016:
    the 28% on the COCO validation set, which only table 8's caption names). A comparison states what the paper
    reports, its "Not given" parts are no claim of missing information; it is checked against its own anchors and
    tables (_widen_to_tables). Only the review subject is widened; the card's anchors stay.
    """
    expanded = []
    for subject in subjects:
        text = subject.value_text
        whole = subject.field == "key_data" or subject.field != "comparison_context" and bool(
            re.search(r'\b(?:no|not|none|without)\b', text, re.I)
            and re.search(r'\b(?:report\w*|provid\w*|present\w*|given|available|contain\w*)\b', text, re.I)
            and re.search(r'\b(?:numeric\w*|data|values?|measure\w*|results?|flux|equation\w*|formula\w*)\b', text, re.I)
            or re.search(r'(?:未|没有|并无|不)(?:明确)?(?:报告|提供|给出|列出|包含).{0,24}(?:数据|数值|结果|公式|测量)', text))
        expanded.append(subject._replace(chunk_ids=list(chunk_texts), item_chunks=None, own=tuple(subject.chunk_ids))
                        if whole else subject)
    return expanded


_CAPTION_RE = re.compile(r"\s*(?:table|tab\.|表)\s*[A-Za-z]?\d", re.I)       # as reading.py's
# At most so many tables join one subject or one stated lead, nearest or fullest first, so a subject stays well
# within a batch's NODE04_BATCH_MAX_SOURCE_CHARS.
_TABLES_PER_NUMBER = 3
_TABLES_PER_COMPARISON = 4
# A table whose text and captions share so many of a comparison's words is its, even when it names no group as the
# card writes it (a table can split "plain-18" into a column "plain" and a row "18 layers").
_MIN_SHARED_WORDS = 8
_WORD_RE = re.compile(r"[a-z0-9][a-z0-9\-.%]*[a-z0-9%]|[\u3400-\u9fff]{2,}")


def _words(text: str) -> set[str]:
    """The words of a text of four letters or more and the names that mix letters and digits (10-crop, top-1)."""
    return {w for w in _WORD_RE.findall(text.casefold())
            if len(w) >= 4 or (re.search(r"\d", w) and re.search(r"[^\W\d_]", w))}


def _tables(rows: list[dict]) -> list[tuple[int, str, list[str]]]:
    """Each table chunk of a paper: its place in the paper, its section, and its chunk with the captions right
    before and after it (which of them is its own is not decided, as in reading.places)."""
    found = []
    for i, row in enumerate(rows):
        if row.get("block_type") == "table":
            captions = [rows[j]["chunk_id"] for j in (i - 1, i + 1)
                        if 0 <= j < len(rows) and _CAPTION_RE.match(str(rows[j].get("text") or ""))]
            found.append((i, str(row.get("section_path") or ""), [row["chunk_id"], *captions]))
    return found


def _widen_to_tables(subjects, fm: dict, rows: list[dict]) -> list:
    """A comparison is checked also against the tables that list at least two of its groups (its one group, if it
    has one) or share many of its words, the closest first: its condition must hold for every table its groups
    come from, and a comparison of a card before v7 has no anchors of its own. Each table comes with the captions
    beside it. As for a key number, only the review subject is widened; the card's anchors stay.
    """
    tables = _tables(rows)
    if not tables:
        return list(subjects)
    texts = {row["chunk_id"]: str(row.get("text") or "").casefold() for row in rows}
    comparisons = fm.get("comparison_context") if isinstance(fm.get("comparison_context"), list) else []
    widened = []
    for subject in subjects:
        comparison = re.fullmatch(r"comparison_context\[(\d+)\]", subject.location)
        if not comparison:
            widened.append(subject)
            continue
        entry = comparisons[int(comparison.group(1))]
        groups = [str(g).casefold() for g in entry.get("groups") or [] if str(g).strip()]
        words = _words(" ".join(str(entry.get(key) or "") for key in ("object", "condition", "scale")))
        least = 2 if len(groups) > 1 else 1
        listed = []
        for i, _section, ids in tables:
            named = sum(g in texts[ids[0]] for g in groups)
            shared = len(words & _words(" ".join(texts[cid] for cid in ids)))
            if named >= least or shared >= _MIN_SHARED_WORDS:
                listed.append((2 * named + shared, i, ids))
        picked = [ids for _score, _i, ids in sorted(listed, key=lambda t: (-t[0], t[1]))][:_TABLES_PER_COMPARISON]
        extra = [cid for ids in picked for cid in ids if cid not in subject.chunk_ids]
        widened.append(subject._replace(chunk_ids=list(dict.fromkeys(subject.chunk_ids + extra))) if extra else subject)
    return widened


# How many chunks a table caption may stand before the chunk it heads.
_HEAD_REACH = 2


def _with_table_heads(subjects, rows: list[dict]) -> list:
    """A chunk at most _HEAD_REACH chunks after a table caption of its section, with no table chunk between, is
    read with that caption and the chunks between: a PDF reader can put a table's column heads in a chunk of their
    own, and the rows of numbers read without them name no work (Zeiler 2014 table 5: "Acc % [22] [27] [21] Ours"
    before its rows). A chunk after a whole table chunk is the text after the table and gets nothing. Each item of
    a subject gets them too; only the review subject is widened, the card's anchors stay.
    """
    heads = {}
    for i, row in enumerate(rows):
        for j in range(i - 1, max(i - 1 - _HEAD_REACH, -1), -1):
            if rows[j].get("section_path") != row.get("section_path") or rows[j].get("block_type") == "table":
                break
            if _CAPTION_RE.match(str(rows[j].get("text") or "")):
                heads[row["chunk_id"]] = [r["chunk_id"] for r in rows[j:i]]
                break

    def headed(chunk_ids):
        return list(dict.fromkeys(cid for own in chunk_ids for cid in (*heads.get(own, ()), own)))

    return [subject._replace(chunk_ids=headed(subject.chunk_ids),
                             item_chunks=None if subject.item_chunks is None
                             else tuple(headed(chunks) for chunks in subject.item_chunks),
                             own=None if subject.own is None else tuple(headed(subject.own)))
            for subject in subjects]


def _review_subjects(fm: dict, rows: list[dict]) -> list:
    """The subjects of a card's first review with the scope each is checked in."""
    chunk_texts = {row["chunk_id"]: row.get("text") or "" for row in rows}
    return _with_table_heads(_widen_to_tables(_whole_paper_scope(_collect_subjects(fm), chunk_texts), fm, rows),
                             rows)


# A key number whose quote states its lead over one cited work ("from [3] by 2.2%") is worked out from the tables of
# its section: when the lead does not hold over that work's row but holds over another cited work's in the same
# column, the paper's text and its table disagree (Zeiler 2014: 2.2 is the lead over [17] in table 4; over [3] it is
# 5.1). Neither review model did this subtraction, even with the table in front of it and a rule asking for it. What
# it finds is marked on the card for a person and not repaired (repair_flow): the card copied the text, which has
# nothing to repair. Left to the review: a relative lead ("16% relative", "1.2 times"), a lead on a data split its
# table does not name, and a table with many numbers, where a lead over some other work could match by chance.
_STATED_LEAD_RE = re.compile(r"\bby\s+(\d+(?:\.\d+)?)\s*(?:%|percent|points?|pp\b)", re.I)
_RELATIVE_RE = re.compile(r"\brelative(?:ly)?\b|\btimes\b|相对|倍", re.I)
_SPLIT_RES = (re.compile(r"\btest\b|测试", re.I), re.compile(r"\bval(?:idation)?\b|验证", re.I))
_CITATION_RE = re.compile(r"\[(\d+)\]")
_SPREAD_RE = re.compile(r"±\s*\d+(?:\.\d+)?")
# A number with its sign, - or − (U+2212); not the 50 of "ResNet-50".
_NUMBER_RE = re.compile(r"(?<![\w.\-−])[-−]?\d+(?:\.\d+)?(?![\w.])")
_MAX_TABLE_NUMBERS = 60


def _table_rows(text: str) -> list[tuple[str, set, dict]]:
    """Each row of a table chunk: its line, the works it cites, and its numbers by column (not the spread after ±).
    The first cell names the row and its numbers do not count, unless a PDF reader merged the row's cells into one
    with more than one number: the row's numbers then fill its last columns (Zeiler 2014 table 4: "| ImageNet-
    pretrained convnet 83.8 ± 0.5 86.5 ± 0.5 | | |")."""
    rows = []
    for line in text.splitlines():
        if line.lstrip().startswith("|") and not re.fullmatch(r"[\s|:\-]*", line):
            cells = [[float(n.replace("−", "-")) for n in _NUMBER_RE.findall(_CITATION_RE.sub(" ", _SPREAD_RE.sub(" ", cell)))]
                     for cell in line.strip().strip("|").split("|")]
            if any(len(numbers) > 1 for numbers in cells):
                merged = [n for numbers in cells for n in numbers]
                columns = dict(zip(range(len(cells) - len(merged), len(cells)), merged))
            else:
                columns = {k: numbers[0] for k, numbers in enumerate(cells) if k and numbers}
            rows.append((line, set(_CITATION_RE.findall(line)), columns))
    return rows


def _lead_pairs(lead: float, decimals: int, theirs: dict, own: list) -> list[tuple[float, float, str]]:
    """(their number, own number, own row) for each number of an own row whose difference from their number in the
    same column is the lead as v17 reads it: less than one unit of the lead's last written digit apart."""
    unit = 10 ** -decimals
    return [(theirs[k], b, line) for line, columns in own for k, b in columns.items()
            if k in theirs and abs(abs(b - theirs[k]) - lead) < unit * (1 - 1e-6)]


def _table_lead_conflicts(fm: dict, rows: list[dict]) -> list[tuple[dict, Problem]]:
    """For each key number whose stated lead over a cited work does not hold in the tables of its section and holds
    over another cited work there: a violation row in the review model's form, and its problem."""
    tables = _tables(rows)
    place = {row["chunk_id"]: (i, str(row.get("section_path") or "")) for i, row in enumerate(rows)}
    texts = {row["chunk_id"]: str(row.get("text") or "") for row in rows}
    key_data = fm.get("key_data") if isinstance(fm.get("key_data"), list) else []
    found = []
    for index, entry in enumerate(key_data):
        if not isinstance(entry, dict) or entry.get("needs_review") is not True or entry.get("chunk_id") not in place:
            continue
        quote = str(entry.get("quote") or "")
        stated = _STATED_LEAD_RE.search(quote)
        works = set(_CITATION_RE.findall(quote[:stated.start()])) if stated else set()
        if len(works) != 1 or _RELATIVE_RE.search(quote):
            continue
        [work] = works
        lead, decimals = float(stated.group(1)), len(stated.group(1).partition(".")[2])
        at, section = place[entry["chunk_id"]]
        near = sorted((t for t in tables if t[1] == section), key=lambda t: (abs(t[0] - at), t[0]))
        conflict = None
        for _i, _section, ids in near[:_TABLES_PER_NUMBER]:
            table = _table_rows(texts[ids[0]])
            named = " ".join(texts[cid] for cid in ids)
            if (not any(work in row[1] for row in table) or sum(len(row[2]) for row in table) > _MAX_TABLE_NUMBERS
                    or not all(split.search(named) for split in _SPLIT_RES if split.search(quote))):
                continue
            own = [(line, columns) for line, cited, columns in table if not cited]
            theirs = [row for row in table if work in row[1]]
            if any(_lead_pairs(lead, decimals, row[2], own) for row in theirs):
                conflict = None                                  # the lead holds in a table of its section
                break
            other = next(((row, pair) for row in table if row[1] and work not in row[1]
                          for pair in _lead_pairs(lead, decimals, row[2], own)), None)
            if other and conflict is None:
                conflict = (ids[0], theirs[0], other)
        if conflict is None:
            continue
        chunk_id, (their_line, _c, their_columns), ((other_line, other_works, _n), (a, b, own_line)) = conflict
        text = texts[chunk_id]
        spans = sorted((text.find(line), text.find(line) + len(line)) for line in (their_line, other_line, own_line))
        value = entry.get("value")
        sample = str(entry.get("sample") or "")
        card_quote = next((part.strip() for part in sample.split("|") if f"[{work}]" in part), None) or json.dumps(
            value, ensure_ascii=False)
        numbers = "、".join(f"{n:g}" for n in their_columns.values())
        row = {"location": f"key_data[{index}]", "item_index": 0, "rule": "R4", "card_quote": card_quote,
               "source_quote": text[spans[0][0]:spans[-1][1]], "evidence_relation": "direct_conflict",
               "detail": (f"R4·原文正文与表不一致：正文说比 [{work}] 高 {stated.group(1)}，表里 [{work}] 是 {numbers}，"
                          f"和本文的数差不出 {stated.group(1)}；差 {stated.group(1)} 的是 [{', '.join(sorted(other_works))}]"
                          f"（{max(a, b):g} − {min(a, b):g}）。卡片照抄了正文；卡片摘录:{card_quote}")}
        found.append((row, Problem(
            source="transcription", severity="error", kind="R4", location=row["location"], field="key_data",
            chunk_id=chunk_id, detail=f"item_index=0；{row['detail']}", quote=json.dumps({
                key: row[key] for key in ("item_index", "card_quote", "source_quote", "evidence_relation")},
                ensure_ascii=False))))
    return found


# Why an anchor has no quote (distill.py writes quote_gap), in the report's words.
_QUOTE_GAP_WORDS = {
    "several_passages": "这一处综合了几段原文，这段里没有哪一句能单独支撑",
    "not_in_passage": "抄出的句子不在这段原文里",
    "garbled_source": "这段原文抽取有乱码，抄不出原句",
    "copy_failed": "补抄原句的调用失败",
}


def _quote_gap_problems(fm: dict) -> list[Problem]:
    """A warning for each anchor of a content field or comparison that has no quote: where, for which items, and
    why (its quote_gap; a card made before every anchor had to quote records none). Warnings change neither the
    verdict nor a credibility."""
    found = []

    def warn(location, field, anchor, items=None):
        why = _QUOTE_GAP_WORDS.get(anchor.get("quote_gap"), "卡片没有记下原因")
        part = f"第 {'、'.join(map(str, items))} 项；" if items else ""
        found.append(Problem(source="transcription", severity="warn", kind="quote_gap", location=location,
                             field=field, chunk_id=anchor.get("chunk_id"), detail=f"{part}缺原句：{why}"))

    sa = fm.get("source_anchor")
    by_field = sa.get("by_field") if isinstance(sa, dict) and isinstance(sa.get("by_field"), dict) else {}
    for name, anchors in by_field.items():
        for k, anchor in enumerate(anchors if isinstance(anchors, list) else []):
            if isinstance(anchor, dict) and not str(anchor.get("quote") or "").strip():
                warn(f"by_field.{name}.anchors[{k}]", name, anchor, anchor_items(anchor))
    cc = fm.get("comparison_context")
    for i, entry in enumerate(cc if isinstance(cc, list) else []):
        anchors = entry.get("anchors") if isinstance(entry, dict) else None
        for k, anchor in enumerate(anchors if isinstance(anchors, list) else []):
            if isinstance(anchor, dict) and not str(anchor.get("quote") or "").strip():
                warn(f"comparison_context[{i}].anchors[{k}]", "comparison_context", anchor)
    return found


def _same_source(distill_model, verify_provider, verify_model):
    """(True, reason) when the card's distill_model and the verify slot share a vendor; a card without
    distill_model counts as the same source. flash and pro are one family.
    """
    if not distill_model:
        return True, "卡无 distill_model 字段,保守按同源处理(核心字段照挂升级异源)"
    dv = _vendor(distill_model)
    vv = (str(verify_provider).lower() if verify_provider else "") or _vendor(verify_model)
    if dv and dv == vv:
        return True, f"distill={distill_model}({dv}) / verify={verify_model}({vv})、同供应商 / 家族(flash-pro 同家族不算异源)"
    return False, None


def _verify_slot():
    """No call is made."""
    from memorive.models.gateway.gateway import current_gateway
    runtime_identity = getattr(current_gateway(), 'review_identity', None)
    if callable(runtime_identity):
        return runtime_identity()
    from memorive.models.gateway.config import MODELS_YAML, GatewayConfig
    cfg = GatewayConfig(MODELS_YAML)
    s = cfg.slot("verify")
    return s.provider, s.model_id


_PROMPT_CACHE = {False: None, True: None}


def _prompt_template(*, recovery_mode: bool = False) -> str:
    cached = _PROMPT_CACHE[recovery_mode]
    if cached is None:
        parts = [_PROMPT_BASE_PATH.read_text(encoding="utf-8")]
        parts.extend(
            path.read_text(encoding="utf-8")
            for path in _PROMPT_DELTA_PATHS
        )
        combined = "\n\n".join(part.rstrip() for part in parts) + "\n"
        if (
            combined.count(_RECOVERY_START) != 1
            or combined.count(_RECOVERY_END) != 1
        ):
            raise RuntimeError("EVIDENCE_REVIEW prompt recovery markers must each appear once")
        if recovery_mode:
            combined = combined.replace(_RECOVERY_START, "").replace(
                _RECOVERY_END,
                "",
            )
        else:
            start = combined.index(_RECOVERY_START)
            end = combined.index(_RECOVERY_END) + len(_RECOVERY_END)
            combined = combined[:start] + combined[end:]
        cached = combined.strip() + "\n"
        _PROMPT_CACHE[recovery_mode] = cached
    return cached


def _build_prompt(
    field_name: str,
    value_text: str,
    chunk_text: str,
    *,
    recovery_mode: bool = False,
) -> str:
    return (_prompt_template(recovery_mode=recovery_mode)
            .replace("__FIELD_NAME__", field_name)
            .replace("__FIELD_VALUE__", value_text)
            .replace("__CHUNK_TEXT__", chunk_text))


_BATCH_POLICY_CACHE = None
_BATCH_PROMPT_CACHE = {"initial": None, "review": None}


def _batch_policy_text() -> str:
    """Reuse the v10+v13+v14 rules without their single-subject I/O shell."""
    global _BATCH_POLICY_CACHE
    if _BATCH_POLICY_CACHE is None:
        base = _PROMPT_BASE_PATH.read_text(encoding="utf-8")
        start = base.index(_RECOVERY_START)
        end = base.index(_RECOVERY_END) + len(_RECOVERY_END)
        base = base[:start] + base[end:]
        input_start = base.index("## 输入")
        decision_start = base.index("## 单一判定顺序")
        output_start = base.index("## 输出")
        policy = (
            base[:input_start].rstrip()
            + "\n\n"
            + base[decision_start:output_start].rstrip()
        )
        deltas = "\n\n".join(
            path.read_text(encoding="utf-8").strip()
            for path in _PROMPT_DELTA_PATHS
        )
        policy = (policy + "\n\n" + deltas).replace(
            "__FIELD_NAME__",
            "subject.field",
        )
        unresolved = (
            "__FIELD_NAME__",
            "__FIELD_VALUE__",
            "__CHUNK_TEXT__",
        )
        if any(marker in policy for marker in unresolved):
            raise RuntimeError("EVIDENCE_REVIEW batch policy contains unresolved single-field marker")
        _BATCH_POLICY_CACHE = policy.strip()
    return _BATCH_POLICY_CACHE


def _batch_prompt_template(stage: str) -> str:
    if stage not in _BATCH_PROMPT_CACHE:
        raise ValueError(f"unknown EVIDENCE_REVIEW batch stage: {stage!r}")
    cached = _BATCH_PROMPT_CACHE[stage]
    if cached is None:
        path = (
            _BATCH_INITIAL_PROMPT_PATH
            if stage == "initial"
            else _BATCH_REVIEW_PROMPT_PATH
        )
        cached = path.read_text(encoding="utf-8")
        if cached.count("__POLICY_TEXT__") != 1:
            raise RuntimeError(f"EVIDENCE_REVIEW batch {stage} prompt policy marker must occur once")
        cached = policy_first(cached, "__POLICY_TEXT__", _batch_policy_text())
        _BATCH_PROMPT_CACHE[stage] = cached
    return cached


def _card_item_texts(value_text: str) -> list[str]:
    nonempty_lines = [line for line in value_text.splitlines() if line.strip()]
    list_items = [line[2:] for line in nonempty_lines if line.startswith("- ")]
    return (
        list_items
        if list_items and len(list_items) == len(nonempty_lines)
        else [value_text]
    )


def _build_batch_input(subjects: list, chunk_texts: dict) -> dict:
    source_ids = []
    seen = set()
    rendered_subjects = []
    for subject in subjects:
        item_texts = _card_item_texts(subject.value_text)
        own = subject.item_chunks is not None and len(subject.item_chunks) == len(item_texts)
        rendered_subjects.append({
            "location": subject.location,
            "field": subject.field,
            "card_items": [
                {"item_index": index, "text": text, **({"chunk_ids": list(subject.item_chunks[index])} if own else {})}
                for index, text in enumerate(item_texts)
            ],
            "chunk_ids": list(subject.chunk_ids),
        })
        for chunk_id in subject.chunk_ids:
            if chunk_id not in seen:
                seen.add(chunk_id)
                source_ids.append(chunk_id)
    return {
        "subjects": rendered_subjects,
        "sources": {
            chunk_id: chunk_texts.get(chunk_id, "")
            for chunk_id in source_ids
        },
    }


def _wire_batch_input(batch_input: dict, source_context: dict) -> dict:
    """The validator keeps the original ids. The prompt names a scope only when it means exactly the sent
    catalog; a retained prior catalog never widens a narrower Delta subject.
    """
    payload = {
        "subjects": batch_input["subjects"],
        "sources": "Use the source-id-to-text mapping in SOURCE_CONTEXT; each subject remains limited to its own chunk_ids.",
    }
    # Only a card whose list items have their own anchors says so, so the prompts of other cards stay as they were.
    item_scoped = any("chunk_ids" in item for row in batch_input["subjects"] for item in row["card_items"])
    item_rule = " A card item that lists its own chunk_ids is judged only against those chunks." if item_scoped else ""
    payload["sources"] += item_rule
    catalog_ids = set(source_context)
    projected = []
    for subject in batch_input["subjects"]:
        row = dict(subject)
        if catalog_ids and set(row["chunk_ids"]) == catalog_ids:
            row.pop("chunk_ids")
            row["source_scope_ref"] = "ALL_SOURCE_CONTEXT"
        projected.append(row)
    candidate = {
        "subjects": projected,
        "sources": "Resolve each subject's chunk_ids or source_scope_ref against SOURCE_CONTEXT. Do not widen its scope."
                   + item_rule,
        "source_scopes": {
            "ALL_SOURCE_CONTEXT": "Exactly all source IDs in the SOURCE_CONTEXT map; no omitted or external sources."
        },
    }
    encoded = lambda value: json.dumps(value, ensure_ascii=False, indent=2)
    return candidate if len(encoded(candidate)) < len(encoded(payload)) else payload


def _partition_batch_subjects(
    subjects: list,
    chunk_texts: dict,
    *,
    max_source_chars: int = NODE04_BATCH_MAX_SOURCE_CHARS,
    max_subjects: int = NODE04_BATCH_MAX_SUBJECTS,
    max_items: int = NODE04_BATCH_MAX_ITEMS,
) -> list[list]:
    """A subject over the source limit is reviewed in shards: all must finish and every violation counts, so
    absence checks stay fail-closed without one request carrying the whole document. A violation that only says
    an item is missing from the given chunks counts only when every shard of it says so (repair_flow
    ._initial_review). A subject checked against the whole paper carries its own chunks in every shard, so each
    shard can find its number with the caption or condition the shard holds.
    """
    if min(max_source_chars, max_subjects, max_items) < 1:
        raise ValueError("EVIDENCE_REVIEW_NODE04_BATCH_LIMIT_INVALID")
    per_subject_units = []
    for subject in subjects:
        shards = _split_chunks(subject.chunk_ids, chunk_texts, max_source_chars)
        if len(shards) > 1 and subject.own:
            own = set(subject.own)
            rest = [cid for cid in subject.chunk_ids if cid not in own]
            carried = sum(len(str(chunk_texts.get(cid, ""))) for cid in own)
            shards = [[cid for cid in subject.chunk_ids if cid in own or cid in part]
                      for part in map(set, _split_chunks(rest, chunk_texts, max_source_chars, carried))]
        per_subject_units.append([
            subject._replace(chunk_ids=ids, item_chunks=None if subject.item_chunks is None else tuple(
                [c for c in item if c in ids] for item in subject.item_chunks))
            for ids in (shards or [[]])
        ])

    # Shards in the same position go together across fields: they often hold the same chunks, which are
    # deduplicated in the request and reuse the provider's cache. A subject checked against the whole paper
    # (a key number, a claim of missing information) goes in batches of its own: next to one, both review models
    # let through a comparison whose condition holds for one of its tables only (He 2016), which a smaller batch
    # mostly caught.
    whole = set(chunk_texts)
    wide = [bool(whole) and set(subject.chunk_ids) >= whole for subject in subjects]
    groups = [[units for units, is_wide in zip(per_subject_units, wide) if is_wide == side] for side in (False, True)]
    if not all(groups):
        groups = [per_subject_units]
    batches = []
    for group in groups:
        units = []
        for shard_index in range(max(map(len, group), default=0)):
            units.extend(rows[shard_index] for rows in group if shard_index < len(rows))
        batches.extend(_fill_batches(units, chunk_texts, max_source_chars, max_subjects, max_items))
    return batches


def _split_chunks(chunk_ids: list, chunk_texts: dict, max_source_chars: int, carried_chars: int = 0) -> list[list]:
    """Chunk ids in order into shards of at most max_source_chars, carried_chars of each shard already taken; a
    chunk larger than that is a shard of its own."""
    shards, current, current_chars = [], [], carried_chars
    for chunk_id in chunk_ids:
        size = len(str(chunk_texts.get(chunk_id, "")))
        if current and current_chars + size > max_source_chars:
            shards.append(current)
            current, current_chars = [], carried_chars
        current.append(chunk_id)
        current_chars += size
    if current:
        shards.append(current)
    return shards


def _fill_batches(units: list, chunk_texts: dict, max_source_chars: int, max_subjects: int, max_items: int) -> list[list]:
    """Subjects in order into batches, each within the limits; a location never twice in one batch."""
    batches, current = [], []
    for subject in units:
        candidate = current + [subject]
        candidate_input = _build_batch_input(candidate, chunk_texts)
        source_chars = sum(len(str(text)) for text in candidate_input["sources"].values())
        item_count = sum(len(row["card_items"]) for row in candidate_input["subjects"])
        duplicate_location = any(row.location == subject.location for row in current)
        if current and (
            len(candidate) > max_subjects
            or item_count > max_items
            or source_chars > max_source_chars
            or duplicate_location
        ):
            batches.append(current)
            current = [subject]
        else:
            current = candidate
    if current:
        batches.append(current)
    return batches


def _source_bound_batch_prompt(template: str, batch_input: dict, *, prior_source_context=None) -> str:
    if set(batch_input) != {"subjects", "sources"}:
        raise ValueError("EVIDENCE_REVIEW_BATCH_CACHE_INPUT_SHAPE_INVALID")
    policy = _batch_policy_text()
    if not template.startswith(policy):
        raise ValueError("EVIDENCE_REVIEW_BATCH_CACHE_POLICY_PREFIX_MISMATCH")
    sources = batch_input["sources"]
    if prior_source_context is not None and all(
        cid in prior_source_context and prior_source_context[cid] == value
        for cid, value in sources.items()
    ):
        sources = prior_source_context
    task = template[len(policy):].lstrip().replace("__BATCH_INPUT_JSON__", json.dumps(
        _wire_batch_input(batch_input, sources), ensure_ascii=False, indent=2))
    coverage = {
        "checked_locations": [row["location"] for row in batch_input["subjects"]],
        "checked_items": [{"location": row["location"],
            "item_indexes": [item["item_index"] for item in row["card_items"]]}
            for row in batch_input["subjects"]],
    }
    task += ("\n\nMandatory output coverage: copy both metadata arrays below exactly into the result. "
        "Separately return one item_reviews judgment for every listed location/item_index pair, "
        "including research_question and subjects with empty anchor lists. The unchanged evidence "
        "policy governs each judgment. Metadata alone never substitutes for an item judgment.\n"
        + json.dumps(coverage, ensure_ascii=False, separators=(",", ":")))
    # Policy and source catalog are stable text for caching. A Delta may keep the catalog its Full review
    # sent; its subjects still see only their own chunk_ids, and changed anchors start a new catalog.
    source = json.dumps(sources, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return policy + "\n\n" + source_first("__CACHE_SOURCE_MAP__\n" + task, "__CACHE_SOURCE_MAP__", source)


def _build_batch_initial_prompt(batch_input: dict) -> str:
    template = _batch_prompt_template("initial")
    if template.count("__BATCH_INPUT_JSON__") != 1:
        raise RuntimeError("EVIDENCE_REVIEW batch initial input marker must occur once")
    return _source_bound_batch_prompt(template, batch_input)


def _build_batch_review_prompt(
    batch_input: dict,
    initial_rows: list[dict],
    *, prior_source_context=None,
) -> str:
    template = _batch_prompt_template("review")
    if (
        template.count("__BATCH_INPUT_JSON__") != 1
        or template.count("__INITIAL_RESULT_JSON__") != 1
    ):
        raise RuntimeError("EVIDENCE_REVIEW batch review markers must each occur once")
    violating_items = {
        (row["location"], row["item_index"])
        for row in initial_rows
    }
    initial_result = {
        "checked_locations": [
            subject["location"] for subject in batch_input["subjects"]
        ],
        "checked_items": [
            {
                "location": subject["location"],
                "item_indexes": [
                    item["item_index"] for item in subject["card_items"]
                ],
            }
            for subject in batch_input["subjects"]
        ],
        "item_reviews": [
            {
                "location": subject["location"],
                "item_index": item["item_index"],
                "status": (
                    "violation"
                    if (subject["location"], item["item_index"])
                    in violating_items
                    else "supported"
                ),
            }
            for subject in batch_input["subjects"]
            for item in subject["card_items"]
        ],
        "violations": [
            {
                key: row[key]
                for key in (
                    "location",
                    "item_index",
                    "rule",
                    "card_quote",
                    "source_quote",
                    "evidence_relation",
                )
            }
            for row in initial_rows
        ],
    }
    return _source_bound_batch_prompt(template.replace(
        "__INITIAL_RESULT_JSON__", json.dumps(initial_result, ensure_ascii=False, indent=2)), batch_input,
        prior_source_context=prior_source_context)


def _parse_batch_response(
    response_text: str,
    expected_locations: list[str],
    expected_items: dict[str, list[int]],
) -> list[dict]:
    if not isinstance(response_text, str) or not response_text.strip():
        raise DecisionError("EVIDENCE_REVIEW 整批响应为空 / 非字符串")
    body = _parser._FENCE_RE.sub("", response_text.strip()).strip()
    obj_text = _parser._first_json_object(body)
    if obj_text is None:
        obj_text = body
    elif "{" in body[body.find(obj_text) + len(obj_text):]:
        raise DecisionError("EVIDENCE_REVIEW 整批响应在首个 JSON 对象后仍含第二对象")
    try:
        data = json.loads(obj_text, object_pairs_hook=_parser._reject_dup_keys)
    except (json.JSONDecodeError, ValueError, RecursionError) as exc:
        raise DecisionError(f"EVIDENCE_REVIEW 整批响应非合法 JSON / 含重复键:{exc}") from exc
    if not isinstance(data, dict) or set(data) != {
        "checked_locations",
        "checked_items",
        "item_reviews",
        "violations",
    }:
        raise DecisionError(
            "EVIDENCE_REVIEW 整批响应顶层须恰含 checked_locations / checked_items / item_reviews / violations"
        )
    checked = data["checked_locations"]
    if (
        not isinstance(checked, list)
        or any(not isinstance(location, str) for location in checked)
        or len(checked) != len(set(checked))
        or set(checked) != set(expected_locations)
        or len(checked) != len(expected_locations)
    ):
        raise DecisionError("EVIDENCE_REVIEW 整批响应未恰好覆盖全部 expected locations")
    checked_items = data["checked_items"]
    if not isinstance(checked_items, list):
        raise DecisionError("EVIDENCE_REVIEW 整批 checked_items 非列表")
    actual_items = {}
    for index, row in enumerate(checked_items):
        if (
            not isinstance(row, dict)
            or set(row) != {"location", "item_indexes"}
        ):
            raise DecisionError(
                f"EVIDENCE_REVIEW 整批 checked_items[{index}] 须恰含 location / item_indexes"
            )
        location = row["location"]
        item_indexes = row["item_indexes"]
        if (
            not isinstance(location, str)
            or location not in expected_items
            or location in actual_items
            or not isinstance(item_indexes, list)
            or any(
                not isinstance(item_index, int) or isinstance(item_index, bool)
                for item_index in item_indexes
            )
            or len(item_indexes) != len(set(item_indexes))
        ):
            raise DecisionError(
                f"EVIDENCE_REVIEW 整批 checked_items[{index}] location / item_indexes 非法"
            )
        actual_items[location] = item_indexes
    if set(actual_items) != set(expected_items) or any(
        actual_items[location] != expected_items[location]
        for location in expected_items
    ):
        raise DecisionError("EVIDENCE_REVIEW 整批响应未按顺序覆盖全部 item_indexes")
    expected_item_keys = {
        (location, item_index)
        for location, item_indexes in expected_items.items()
        for item_index in item_indexes
    }
    item_reviews = data["item_reviews"]
    if not isinstance(item_reviews, list):
        raise DecisionError("EVIDENCE_REVIEW 整批 item_reviews 非列表")
    actual_reviews = {}
    for index, row in enumerate(item_reviews):
        if (
            not isinstance(row, dict)
            or set(row) != {"location", "item_index", "status"}
        ):
            raise DecisionError(
                f"EVIDENCE_REVIEW 整批 item_reviews[{index}] 须恰含 location / item_index / status"
            )
        key = (row["location"], row["item_index"])
        if (
            not isinstance(row["location"], str)
            or type(row["item_index"]) is not int
            or key not in expected_item_keys
            or key in actual_reviews
            or row["status"] not in ("supported", "violation")
        ):
            raise DecisionError(
                f"EVIDENCE_REVIEW 整批 item_reviews[{index}] location / item_index / status 非法"
            )
        actual_reviews[key] = row["status"]
    if set(actual_reviews) != expected_item_keys:
        raise DecisionError("EVIDENCE_REVIEW 整批 item_reviews 未恰好覆盖全部 items")
    rows = data["violations"]
    if not isinstance(rows, list):
        raise DecisionError("EVIDENCE_REVIEW 整批 violations 非列表")
    item_keys = []
    evidence_rows = []
    expected = set(expected_locations)
    evidence_keys = {
        "rule",
        "card_quote",
        "source_quote",
        "evidence_relation",
    }
    for index, row in enumerate(rows):
        if not isinstance(row, dict) or set(row) != evidence_keys | {
            "location",
            "item_index",
        }:
            raise DecisionError(
                f"EVIDENCE_REVIEW 整批 violations[{index}] 须恰含 location / item_index + 四字段证据"
            )
        location = row["location"]
        item_index = row["item_index"]
        if (
            not isinstance(location, str)
            or location not in expected
            or not isinstance(item_index, int)
            or isinstance(item_index, bool)
            or item_index not in expected_items[location]
        ):
            raise DecisionError(
                f"EVIDENCE_REVIEW 整批 violations[{index}] location / item_index 不属于待核集合"
            )
        item_keys.append((location, item_index))
        evidence = {key: row[key] for key in evidence_keys}
        if (
            evidence["evidence_relation"]
            in {"direct_conflict", "explicit_omission"}
            and not evidence["source_quote"]
        ):
            # A verdict without literal source evidence cannot be a direct conflict or omission: the violation is
            # kept, downgraded to R8 for this item only; the later validator still drops the item.
            evidence["evidence_relation"] = "missing_from_given_chunks"
            evidence["source_quote"] = None
        evidence_rows.append(evidence)
    parsed = parse_violations(
        json.dumps({"violations": evidence_rows}, ensure_ascii=False),
        require_evidence=True,
    )
    violating_items = set(item_keys)
    if any(
        actual_reviews[key]
        != ("violation" if key in violating_items else "supported")
        for key in expected_item_keys
    ):
        raise DecisionError("EVIDENCE_REVIEW 整批 item_reviews 与 violations 不一致")
    parsed_rows = [
        {"location": key[0], "item_index": key[1], **violation}
        for key, violation in zip(item_keys, parsed)
    ]
    return parsed_rows


def _invalid_evidence_feedback(row, subject, chunk_texts, error) -> str:
    """Search hints never become accepted evidence."""
    quote = row.get("source_quote")
    candidates = []
    if isinstance(quote, str) and quote:
        for chunk_id in _item_scope(subject, row.get("item_index")):
            source = chunk_texts.get(chunk_id, "")
            match = SequenceMatcher(None, quote, source, autojunk=False).find_longest_match()
            if match.size < min(24, max(8, len(quote) // 2)):
                continue
            start = max(0, match.b - 160)
            end = min(len(source), match.b + match.size + 160)
            candidates.append((match.size, chunk_id, start, end, source[start:end]))
    hints = [
        {"chunk_id": cid, "start_offset": start, "end_offset": end, "literal_excerpt": text}
        for _, cid, start, end, text in sorted(candidates, key=lambda x: (-x[0], x[1]))[:3]
    ]
    detail = {
        "location": row.get("location"), "item_index": row.get("item_index"),
        "rejected_evidence": row, "anchored_source_search_hints": hints,
    }
    return (
        f"{error}. Invalid evidence details: {json.dumps(detail, ensure_ascii=False)}. "
        "Search hints are literal excerpts from this subject's authorized chunks, not a verdict "
        "or an automatically accepted replacement. Re-extract a continuous verbatim quote "
        "from the original source, with no inserted or omitted words, numbers or signs. "
        "Return the complete same review bundle; preserve genuine violations."
    )


def _validate_batch_rows(
    rows: list[dict],
    subjects_by_location: dict,
    chunk_texts: dict,
) -> list[Problem]:
    problems = []
    for row in rows:
        subject = subjects_by_location[row["location"]]
        scope = _item_scope(subject, row["item_index"])
        chunk_text = "\n\n".join(
            chunk_texts.get(chunk_id, "")
            for chunk_id in scope
        ).strip()
        try:
            validated = _validate_violation_evidence(row, subject.value_text, chunk_text)
        except DecisionError as error:
            raise DecisionError(_invalid_evidence_feedback(row, subject, chunk_texts, error)) from error
        item_texts = _card_item_texts(subject.value_text)
        item_index = row["item_index"]
        if validated["card_quote"] not in item_texts[item_index]:
            raise DecisionError(
                _invalid_evidence_feedback(row, subject, chunk_texts,
                    "EVIDENCE_REVIEW 整批 violation.card_quote 不属于声明的 item_index")
            )
        source_id = scope[0] if scope else None
        if validated["source_quote"] is not None:
            source_id = next((cid for cid in scope
                              if validated["source_quote"] in chunk_texts.get(cid, "")), None)
            if source_id is None:
                raise DecisionError(_invalid_evidence_feedback(
                    row, subject, chunk_texts, "source_quote must come from a single anchored chunk"
                ))
        evidence_quote = json.dumps({
            "item_index": item_index,
            "card_quote": validated["card_quote"],
            "source_quote": validated["source_quote"],
            "evidence_relation": validated["evidence_relation"],
        }, ensure_ascii=False)
        problems.append(Problem(
            source="transcription",
            severity="error",
            kind=validated["rule"],
            location=subject.location,
            field=subject.field,
            chunk_id=source_id,
            detail=f"item_index={item_index}；{validated['detail']}",
            quote=evidence_quote,
        ))
    return problems


def _is_cjk_character(char: str) -> bool:
    """Restoring spaces never crosses an English word boundary, a digit or punctuation."""
    if not char:
        return False
    codepoint = ord(char)
    return (
        0x3400 <= codepoint <= 0x4DBF
        or 0x4E00 <= codepoint <= 0x9FFF
        or 0xF900 <= codepoint <= 0xFAFF
        or 0x20000 <= codepoint <= 0x2FA1F
    )


def _normalize_cjk_pdf_whitespace(text: str) -> tuple[str, list[int]]:
    """Only spaces between two CJK characters go; offsets map back to the original."""
    normalized, offsets = [], []
    index = 0
    while index < len(text):
        if not text[index].isspace():
            normalized.append(text[index])
            offsets.append(index)
            index += 1
            continue
        run_end = index + 1
        while run_end < len(text) and text[run_end].isspace():
            run_end += 1
        left = text[index - 1] if index > 0 else ""
        right = text[run_end] if run_end < len(text) else ""
        if not (_is_cjk_character(left) and _is_cjk_character(right)):
            for offset in range(index, run_end):
                normalized.append(text[offset])
                offsets.append(offset)
        index = run_end
    return "".join(normalized), offsets


def _recover_unique_cjk_pdf_quote(source_quote: str, chunk_text: str) -> str | None:
    """None unless the match is unique."""
    normalized_quote, _ = _normalize_cjk_pdf_whitespace(source_quote)
    normalized_chunk, offsets = _normalize_cjk_pdf_whitespace(chunk_text)
    if (
        not normalized_quote
        or sum(not char.isspace() for char in normalized_quote) < 8
    ):
        return None
    match_start = normalized_chunk.find(normalized_quote)
    if match_start < 0 or normalized_chunk.find(normalized_quote, match_start + 1) >= 0:
        return None
    match_end = match_start + len(normalized_quote) - 1
    if match_end >= len(offsets):
        return None
    candidate = chunk_text[offsets[match_start]:offsets[match_end] + 1]
    candidate_normalized, _ = _normalize_cjk_pdf_whitespace(candidate)
    if candidate_normalized != normalized_quote or candidate not in chunk_text:
        return None
    return candidate


def _recover_unique_pdf_whitespace_quote(source_quote: str, chunk_text: str) -> str | None:
    """Only runs of whitespace may differ. Spelling, punctuation, numbers, signs and words are never
    repaired, and an ambiguous match stays invalid.
    """
    def normalize(text):
        chars, offsets = [], []
        for index, char in enumerate(text):
            if char.isspace():
                if chars and chars[-1] == " ":
                    continue
                char = " "
            chars.append(char)
            offsets.append(index)
        return "".join(chars), offsets

    quote, _ = normalize(source_quote)
    source, offsets = normalize(chunk_text)
    if sum(not char.isspace() for char in quote) < 8:
        return None
    start = source.find(quote)
    if start < 0 or source.find(quote, start + 1) >= 0:
        return None
    candidate = chunk_text[offsets[start]:offsets[start + len(quote) - 1] + 1]
    return candidate if normalize(candidate)[0] == quote else None


def _validate_violation_evidence(violation: dict, value_text: str, chunk_text: str) -> dict:
    """A quote not found in the given chunks turns the violation into an R8 anchor misplacement."""
    card_quote = violation.get("card_quote")
    if not isinstance(card_quote, str) or not card_quote or card_quote not in value_text:
        raise DecisionError("EVIDENCE_REVIEW evidence.card_quote 不是卡上内容的连续逐字子串(不落错误信用档)")

    relation = violation.get("evidence_relation")
    source_quote = violation.get("source_quote")
    detail = str(violation.get("detail") or "").strip()
    if relation == "missing_from_given_chunks":
        if source_quote is not None:
            raise DecisionError("EVIDENCE_REVIEW missing_from_given_chunks 的 source_quote 必须为 null")
        if not detail.startswith("疑锚点归位"):
            detail = ("疑锚点归位·仅当前给定 chunks 未见，不能证明全篇不存在；"
                      + detail)
        return {
            "rule": "R8",
            "card_quote": card_quote,
            "source_quote": None,
            "evidence_relation": relation,
            "detail": detail,
        }

    if relation not in {"direct_conflict", "explicit_omission"}:
        raise DecisionError(f"EVIDENCE_REVIEW evidence_relation 非法:{relation!r}")
    if not isinstance(source_quote, str) or not source_quote:
        raise DecisionError("EVIDENCE_REVIEW evidence.source_quote 不是锚定原文的连续逐字子串(不落错误信用档)")
    if source_quote not in chunk_text:
        source_quote = (
            _recover_unique_cjk_pdf_quote(source_quote, chunk_text)
            or _recover_unique_pdf_whitespace_quote(source_quote, chunk_text)
        )
        if source_quote is None:
            raise DecisionError("EVIDENCE_REVIEW evidence.source_quote 不是锚定原文的连续逐字子串(不落错误信用档)")
    if relation == "explicit_omission":
        return {
            "rule": violation["rule"],
            "card_quote": card_quote,
            "source_quote": source_quote,
            "evidence_relation": relation,
            "detail": (
                f"{violation['rule']}·双侧逐字证据显示关键内容遗漏；"
                f"卡片摘录:{card_quote}；完整原文摘录:{source_quote}"
            ),
        }

    source_start = chunk_text.find(source_quote)
    card_elsewhere = (
        source_start >= 0
        and (
            card_quote in chunk_text[:source_start]
            or card_quote in chunk_text[source_start + len(source_quote):]
        )
    )
    if card_elsewhere:
        detail = (
            f"{violation['rule']}·锚定原文内部冲突；"
            "卡片摘录也逐字出现于冲突摘录之外的同一组锚定原文；"
            f"卡片摘录:{card_quote}；冲突原文摘录:{source_quote}"
        )
    else:
        detail = (
            f"{violation['rule']}·双侧逐字证据冲突；"
            f"卡片摘录:{card_quote}；原文摘录:{source_quote}"
        )
    return {
        "rule": violation["rule"],
        "card_quote": card_quote,
        "source_quote": source_quote,
        "evidence_relation": relation,
        "detail": detail,
    }


def _propagate_literal_direct_conflicts(
    problems: list[Problem],
    subjects: list,
    chunk_texts: dict,
    checked_locations: list[str],
) -> list[Problem]:
    """Only by_field subjects, and only when both quotes are literal in the target's value and its own
    anchored chunks. Omissions and key_data never spread.
    """
    out = list(problems)
    checked = set(checked_locations)
    existing = set()
    occupied_direct_source = set()
    seeds = []
    for problem in problems:
        if (
            problem.source != "transcription"
            or problem.kind not in _VALID_RULES
            or not isinstance(problem.quote, str)
        ):
            continue
        try:
            evidence = json.loads(problem.quote)
        except (json.JSONDecodeError, TypeError):
            continue
        key = (
            problem.location,
            problem.kind,
            evidence.get("card_quote"),
            evidence.get("source_quote"),
            evidence.get("evidence_relation"),
        )
        existing.add(key)
        if evidence.get("evidence_relation") == "direct_conflict":
            occupied_direct_source.add((
                problem.location,
                evidence.get("source_quote"),
            ))
            seeds.append((problem, evidence))

    for problem, evidence in seeds:
        card_quote = evidence.get("card_quote")
        source_quote = evidence.get("source_quote")
        if not isinstance(card_quote, str) or not isinstance(source_quote, str):
            continue
        for subject in subjects:
            if (
                subject.location not in checked
                or not subject.location.startswith("by_field.")
            ):
                continue
            # An item with its own anchors spreads only to chunks of the items that hold the quote.
            scope = subject.chunk_ids if subject.item_chunks is None else list(dict.fromkeys(
                cid for index, text in enumerate(_card_item_texts(subject.value_text))
                if card_quote in text for cid in _item_scope(subject, index)))
            chunk_text = "\n\n".join(
                chunk_texts.get(chunk_id, "")
                for chunk_id in scope
            ).strip()
            source_id = next((cid for cid in scope if source_quote in chunk_texts.get(cid, "")), None)
            if card_quote not in subject.value_text or source_id is None:
                continue
            if (subject.location, source_quote) in occupied_direct_source:
                continue
            key = (
                subject.location,
                problem.kind,
                card_quote,
                source_quote,
                "direct_conflict",
            )
            if key in existing:
                continue
            normalized = _validate_violation_evidence(
                {
                    "rule": problem.kind,
                    "card_quote": card_quote,
                    "source_quote": source_quote,
                    "evidence_relation": "direct_conflict",
                    "detail": problem.detail,
                },
                subject.value_text,
                chunk_text,
            )
            evidence_quote = json.dumps({
                "card_quote": normalized["card_quote"],
                "source_quote": normalized["source_quote"],
                "evidence_relation": normalized["evidence_relation"],
            }, ensure_ascii=False)
            out.append(Problem(
                source="transcription",
                severity="error",
                kind=problem.kind,
                location=subject.location,
                field=subject.field,
                chunk_id=source_id,
                detail=(
                    "同卡跨字段逐字证据传播；" + normalized["detail"]
                ),
                quote=evidence_quote,
            ))
            existing.add(key)
            occupied_direct_source.add((subject.location, source_quote))
    return out


def _batch_verify_calls(call_verify, locations: list[str], *, bypass_cache: bool):
    if call_verify is not None:
        return call_verify, call_verify
    verify = partial(_default_call_verify, locations=locations)
    return partial(verify, bypass_cache=bypass_cache), partial(verify, bypass_cache=True)


def _default_call_verify(
    prompt: str, *, locations: list[str] | None = None, bypass_cache: bool = False
) -> str:
    from memorive.models.gateway import call
    # max_tokens covers Sonnet 5's thinking (xhigh) and the JSON. The region check already ran once per
    # card.
    payload = {"messages": [{"role": "user", "content": prompt}], "max_tokens": 16384, "timeout": 180}
    if locations:
        payload["review_locations"] = locations
    resp = call("verify", payload, bypass_cache=bypass_cache)
    return resp.get("text") or ""


# ── the region check before the verify call (Anthropic is overseas) ──
# Only "not gated, reason in _REGION_PASS_REASONS" passes; anything else, a future reason too,
# stops with DecisionError and the card stays pending for a person.
_REGION_PASS_REASONS = ("domestic_skip", "region_ok")


def _default_region_check() -> None:
    from memorive.models.gateway import region_preflight
    from memorive.models.gateway.errors import GatewayError
    try:
        rc = region_preflight("verify")
    except GatewayError as e:
        raise DecisionError(f"EVIDENCE_REVIEW verify 区域门预检失败(可重跑):{type(e).__name__}: {e}") from e
    if (not rc.get("gated")) and rc.get("reason") in _REGION_PASS_REASONS:
        return
    msg = rc.get("message") or f"区域门挡下:reason={rc.get('reason')}, gated={rc.get('gated')}"
    raise DecisionError(f"EVIDENCE_REVIEW verify 区域门挡下(卡留 pending 报人工、绝不硬撞 403):{msg}")


def _evidence_review_local_ready() -> bool:
    """No local review model is built, so entrusted data always stops."""
    return False


def _ownership_gate(fm) -> None:
    """Like distillation's: only 'self' may reach the cloud model. entrusted needs a local model (there is
    none), and missing or unknown stops too. It runs before any outside call.
    """
    own = fm.get("data_ownership") if isinstance(fm, dict) else None
    if own == "self":
        return
    if own == "entrusted" and _evidence_review_local_ready():
        return                                             # a ready local review model (there is none)
    msg = (f"数据归属非明确 self(得 {own!r};entrusted / 缺失 / 未知一律挡)+ 本地 EVIDENCE_REVIEW 校核槽未就绪(Core 占位)→ "
           "fail-closed 挡下;绝不静默送 Haiku 境外云、手动订阅档亦不可绕过(承归属安全阀·对齐 distill 口径)")
    title = fm.get("title") if isinstance(fm, dict) else None
    log_reason("EVIDENCE_REVIEW", "EVIDENCE_REVIEW 归属安全阀挡下", msg, event_category="verify", target=str(title or ""))
    raise OwnershipFailClosed(msg)


_BATCH_TECHNICAL_RETRY_MARKER = "EVIDENCE_REVIEW_BATCH_TECHNICAL_RETRY"


def _bind_batch_rows_to_exact_card_items(
    rows: list[dict],
    subjects_by_location: dict,
    chunk_texts: dict,
) -> list[dict]:
    """Replace model-written Card paraphrases with the indexed local Card item."""
    from memorive.documents.card_review.source_units import augment_review_rows

    augmented = augment_review_rows(
        rows, subjects_by_location, chunk_texts, _card_item_texts
    )
    bound = []
    for row in augmented:
        normalized = dict(row)
        subject = subjects_by_location.get(normalized.get("location"))
        item_index = normalized.get("item_index")
        items = _card_item_texts(subject.value_text) if subject is not None else []
        card_quote = normalized.get("card_quote")
        if (
            isinstance(item_index, int)
            and not isinstance(item_index, bool)
            and 0 <= item_index < len(items)
            and items[item_index].strip()
            and (
                not isinstance(card_quote, str)
                or card_quote not in items[item_index]
            )
        ):
            normalized["card_quote"] = items[item_index].strip()
        bound.append(normalized)
    return bound


def _build_batch_technical_retry_prompt(
    prompt: str,
    *,
    stage: str,
    error: Exception,
) -> str:
    """Retry only an invalid batch envelope; never resample a semantic verdict."""
    return (
        f"{prompt}\n\n{_BATCH_TECHNICAL_RETRY_MARKER}\n"
        f"The previous {stage} response failed the technical output contract: "
        f"{error}. Re-check the entire same bundle and return one complete JSON "
        "object matching the required schema. This is a technical retry, not "
        "permission to relax evidence rules or erase genuine violations. "
        "Every card_quote must be a non-empty continuous substring copied from "
        "the exact indexed Card item; never emit a field label, placeholder, or "
        "empty string. For direct_conflict or explicit_omission, source_quote "
        "must be one continuous verbatim substring copied from the authorized "
        "source text, preserving every character, number, sign, and space. If "
        "you cannot provide that exact source substring for a claimed violation, "
        "keep the item as a violation but use rule R8, evidence_relation "
        "missing_from_given_chunks, and source_quote null."
    )


def _contain_exhausted_batch_evidence(
    rows: list[dict],
    subjects_by_location: dict,
    chunk_texts: dict,
) -> tuple[list[dict], list[Problem]]:
    """Used after the reply and both corrections failed: an item whose evidence still does not validate
    becomes R8 missing_from_given_chunks, so the repair drops it. Other rows keep their validated
    evidence and the document goes on.
    """
    contained = []
    for row in rows:
        try:
            _validate_batch_rows([row], subjects_by_location, chunk_texts)
            contained.append(dict(row))
            continue
        except DecisionError:
            pass

        subject = subjects_by_location.get(row.get("location"))
        item_index = row.get("item_index")
        items = _card_item_texts(subject.value_text) if subject is not None else []
        if (
            not isinstance(item_index, int)
            or isinstance(item_index, bool)
            or not 0 <= item_index < len(items)
            or not items[item_index].strip()
        ):
            raise DecisionError("EVIDENCE_REVIEW exhausted-batch item binding is invalid")
        contained.append({
            "location": row["location"],
            "item_index": item_index,
            "rule": "R8",
            "card_quote": items[item_index].strip(),
            "source_quote": None,
            "evidence_relation": "missing_from_given_chunks",
        })
    return contained, _validate_batch_rows(
        contained, subjects_by_location, chunk_texts
    )


def _run_batch_stage_with_one_contract_retry(
    prompt: str,
    *,
    stage: str,
    expected_locations: list[str],
    expected_items: dict[str, list[int]],
    subjects_by_location: dict,
    chunk_texts: dict,
    call,
    retry_call,
) -> tuple[list[dict], list[Problem]]:
    """Despite the name, up to two corrections of the output contract."""
    last_bound_rows = None
    try:
        response = call(prompt)
        rows = _parse_batch_response(
            response,
            expected_locations,
            expected_items,
        )
        rows = _bind_batch_rows_to_exact_card_items(
            rows, subjects_by_location, chunk_texts
        )
        last_bound_rows = rows
        return rows, _validate_batch_rows(
            rows,
            subjects_by_location,
            chunk_texts,
        )
    except GatewayError as first_error:
        raise BatchContractExhausted(
            f"EVIDENCE_REVIEW {stage} transport retries exhausted for this bounded batch: {first_error}"
        ) from first_error
    except DecisionError as error:
        last_error = error

    for _ in range(2):
        retry_prompt = _build_batch_technical_retry_prompt(
            prompt,
            stage=stage,
            error=last_error,
        )
        try:
            retry_response = retry_call(retry_prompt)
            retry_rows = _parse_batch_response(
                retry_response,
                expected_locations,
                expected_items,
            )
            retry_rows = _bind_batch_rows_to_exact_card_items(
                retry_rows, subjects_by_location, chunk_texts
            )
            last_bound_rows = retry_rows
            return retry_rows, _validate_batch_rows(
                retry_rows,
                subjects_by_location,
                chunk_texts,
            )
        except GatewayError as transport_error:
            raise BatchContractExhausted(
                f"EVIDENCE_REVIEW {stage} transport retries exhausted for this bounded batch: "
                f"{transport_error}"
            ) from transport_error
        except DecisionError as error:
            last_error = error
    if last_bound_rows is not None:
        try:
            return _contain_exhausted_batch_evidence(
                last_bound_rows, subjects_by_location, chunk_texts
            )
        except DecisionError as containment_error:
            last_error = containment_error
    raise BatchContractExhausted(
        f"EVIDENCE_REVIEW {stage} controlled technical attempts failed three times; "
        f"stopped fail-closed: {last_error}"
    ) from last_error


def transcription_verify(
    card_path, *, call_verify=None, region_check=None, bypass_cache: bool = False
) -> "_report.EvidenceReviewReport":
    """Writes an EvidenceReviewReport and changes no card state (verify_and_drive does). call_verify and
    region_check can be injected by tests; bypass_cache is only for a disaster-recovery retry.
    """
    card_path = Path(card_path)
    fm = _read_frontmatter(card_path)
    _ownership_gate(fm)
    # The region check runs on the real gateway path only, as for the analysis.
    if region_check is not None:
        region_check()
    elif call_verify is None:
        _default_region_check()
    rows = _load_chunks(card_path)
    chunk_texts = {row["chunk_id"]: row.get("text") or "" for row in rows}
    verify_provider, verify_model = _verify_slot()
    distill_model = fm.get("distill_model")
    same_src, same_reason = _same_source(distill_model, verify_provider, verify_model)

    problems, checked_core, checked_locations = _quote_gap_problems(fm), [], []
    subjects = _review_subjects(fm, rows)
    eligible_subjects = []
    for subj in subjects:
        chunk_text = "\n\n".join(chunk_texts.get(c, "") for c in subj.chunk_ids).strip()
        if not subj.value_text.strip() or not chunk_text:
            problems.append(Problem(source="transcription", severity="warn", kind="malformed_subject",
                                    location=subj.location, field=subj.field,
                                    chunk_id=subj.chunk_ids[0] if subj.chunk_ids else None,
                                    detail="无字段值 / 无 chunk 原文,跳过回原文复核(未发空 subject)"))
            continue
        eligible_subjects.append(subj)
        checked_locations.append(subj.location)            # the subjects really sent; anything not listed stays unknown, never verified
        if subj.field in _CORE_FIELDS:
            checked_core.append(subj.location)

    if eligible_subjects:
        expected_locations = [subject.location for subject in eligible_subjects]
        call, technical_retry_call = _batch_verify_calls(
            call_verify, expected_locations, bypass_cache=bypass_cache
        )
        subjects_by_location = {
            subject.location: subject for subject in eligible_subjects
        }
        batch_input = _build_batch_input(eligible_subjects, chunk_texts)
        expected_items = {
            subject["location"]: [
                item["item_index"] for item in subject["card_items"]
            ]
            for subject in batch_input["subjects"]
        }
        from memorive.platform.progress import scope
        with scope('CARD_REVIEW', ['initial', 'final']) as node_units:
            initial_rows, _ = _run_batch_stage_with_one_contract_retry(
                _build_batch_initial_prompt(batch_input),
                stage="initial review",
                expected_locations=expected_locations,
                expected_items=expected_items,
                subjects_by_location=subjects_by_location,
                chunk_texts=chunk_texts,
                call=call,
                retry_call=technical_retry_call,
            )
            node_units.complete("initial")
            final_rows, final_problems = _run_batch_stage_with_one_contract_retry(
                _build_batch_review_prompt(
                    batch_input,
                    initial_rows,
                ),
                stage="final review",
                expected_locations=expected_locations,
                expected_items=expected_items,
                subjects_by_location=subjects_by_location,
                chunk_texts=chunk_texts,
                call=call,
                retry_call=technical_retry_call,
            )
            node_units.complete("final")
            problems.extend(final_problems)
    problems.extend(problem for row, problem in _table_lead_conflicts(fm, rows) if row["location"] in checked_locations)

    # An identical verified direct conflict spreads to fields sharing the anchor, without another call.
    problems = _propagate_literal_direct_conflicts(
        problems,
        subjects,
        chunk_texts,
        checked_locations,
    )

    # malformed subjects and low same-source confidence do not change the verdict
    verdict = "FAIL" if any(p.kind in _VALID_RULES for p in problems) else "PASS"
    confidence = _report.CONFIDENCE_SAME_SOURCE if same_src else _report.CONFIDENCE_CROSS_SOURCE
    upgrade_pending = ([f"{loc}(核心字段,同供应商复核,可配置其他供应商再核)" for loc in checked_core]
                       if same_src else [])
    paper_id = (fm.get("source_anchor") or {}).get("paper_id") if isinstance(fm.get("source_anchor"), dict) else None
    rep = _report.EvidenceReviewReport(
        report_id=_report.gen_report_id(paper_id or "unknown"),
        paper_id=paper_id or "unknown", card=str(card_path), verdict=verdict, problems=problems,
        confidence=confidence, same_source_reason=same_reason, upgrade_pending=upgrade_pending,
        distill_model=distill_model, verify_model=verify_model, checked_at=_now_iso(),
        checked_count=len(checked_locations), checked_locations=checked_locations)
    _report.write_report(rep)
    return rep


def make_evidence_review_source(*, call_verify=None, region_check=None):
    """The transcription check as auto_review's decision_source: Callable[[Path], ReviewDecision]."""
    def evidence_review_transcription_source(card_path):
        rep = transcription_verify(card_path, call_verify=call_verify, region_check=region_check)
        verdict = Verdict.PASS if rep.verdict == "PASS" else Verdict.FAIL
        rules = sorted({p.kind for p in rep.problems if p.kind in _VALID_RULES})
        return ReviewDecision(verdict, reason_summary=(",".join(rules) or None), report_id=rep.report_id)
    return evidence_review_transcription_source


def verify_and_drive(card_path, *, call_verify=None, region_check=None, escalate_after=2) -> AutoResult:
    """The older whole-card path: FAIL quarantines the card and no per-entry credibility is written. Graded
    admission goes through grade_and_admit; do not admit graded cards with this.
    """
    return auto_review(Path(card_path), make_evidence_review_source(call_verify=call_verify, region_check=region_check),
                       trigger=Trigger.EVIDENCE_REVIEW_VERDICT, escalate_after=escalate_after)
