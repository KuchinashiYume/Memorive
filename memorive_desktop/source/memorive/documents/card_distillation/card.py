"""Builds and writes a [Card]: the checked fields as front matter in the card schema's order (the
model's {value, anchors} shape is never written).
- 7 core fields with by_field anchors [{chunk_id, quote, section_page}]; high-risk fields carry a
  verbatim quote, combined fields may have null. An anchor of a list field also names the items it
  supports (items); the rules for that are here, below LIST_FIELDS.
- key_data entries {value, unit, metric, sample, stat, quote, chunk_id, needs_review}; each quote is
  verbatim, or distillation refuses the card.
- Extra blocks: comparison context (each comparison with its own anchors), limitations and outlook,
  terms, citations.
"""
from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

import yaml

from memorive.documents.card_distillation.config import CARD_SCHEMA_VERSION
from memorive.documents.card_distillation.errors import CardExistsError

# -- credibility (graded admission) --
# One per field and key_data entry: no review finding is verified, a probable anchor misplacement
# anchor_uncertain, a real violation flagged; unknown until reviewed.
CRED_VERIFIED = "verified"
CRED_ANCHOR_UNCERTAIN = "anchor_uncertain"
CRED_FLAGGED = "flagged"
CRED_UNKNOWN = "unknown"
CREDIBILITIES = frozenset({CRED_VERIFIED, CRED_ANCHOR_UNCERTAIN, CRED_FLAGGED, CRED_UNKNOWN})
# The not-checked mark is on a card from the start, so no way of admitting it puts an unknown entry
# into active unmarked; only verified has danger=None. grading._mark uses these two constants too.
DANGER_UNKNOWN_KD = "⚠ 数值 EVIDENCE_REVIEW 未核(未收为异源核对象 / 锚点缺失 / 缺 chunk)·勿直接引·须核原文"
DANGER_UNKNOWN_FIELD = "⚠ 该字段 EVIDENCE_REVIEW 未核(未收为异源核对象 / 锚点缺失 / 缺 chunk)·勿直接引·须核原文"


def unverified_marks(language: str) -> tuple[str, str]:
    """The not-checked marks (for a field, for a number) in the card's language, as detect_card_lang gives it."""
    if language == "zh":
        return DANGER_UNKNOWN_FIELD, DANGER_UNKNOWN_KD
    if language == "ja":
        return "未検証の項目です。引用前に原文を確認してください。", "未検証の数値です。引用前に原文を確認してください。"
    return "Unverified field; check the source before citing.", "Unverified value; check the source before citing."

_FENCE_RE = re.compile(r"(?m)^---[ \t]*\r?$")   # CRLF-safe front matter fence (the same as in memorive/documents/card_states/card_io)

# The six core content fields (the 7th, source_anchor, anchors them all and is built apart).
CONTENT_FIELDS = ["research_question", "research_object", "method",
                  "key_results", "author_conclusion", "boundary_conditions"]
LIST_FIELDS = {"research_object", "method", "boundary_conditions"}
FINAL_COMPLETION_STATUSES = frozenset({"complete", "passed_with_omissions"})


# -- which items of a list field an anchor supports (schema v7) --
# From v7 an anchor of a list field names the items it supports in "items": indexes into the field's
# list, from 0. An anchor without "items", as every anchor of an older card, stands for the whole
# field. Distillation, the segmented merge and the review's repairs write items with these helpers;
# a card's entries (entries.py) and the review (card_review/transcription.py) read them with
# item_anchor_positions, so an item is checked and shown with the same anchors.

def anchor_items(anchor) -> list[int] | None:
    """The item indexes an anchor names, sorted; None when it names none."""
    items = anchor.get("items") if isinstance(anchor, dict) else None
    if not isinstance(items, list):
        return None
    return sorted({i for i in items if type(i) is int and i >= 0}) or None


def item_anchor_positions(anchors, index: int) -> tuple[list[int], bool]:
    """The positions in a list field's anchors that stand for its item `index`, and whether they are the
    item's own: the anchors that name the item; when none does, those that name no item."""
    anchors = anchors if isinstance(anchors, list) else []
    own = [p for p, a in enumerate(anchors) if index in (anchor_items(a) or ())]
    if own:
        return own, True
    # COMPATIBILITY (兼容): a v6 or older card names no items, so every item reads all its field's anchors.
    return [p for p, a in enumerate(anchors) if isinstance(a, dict) and anchor_items(a) is None], False


def with_items(anchor: dict, items) -> dict:
    """The anchor naming these items, written last; without items when there are none."""
    out = {k: v for k, v in anchor.items() if k != "items"}
    if items:
        out["items"] = sorted(set(items))
    return out


def merge_item_anchors(anchors: list[dict]) -> list[dict]:
    """Anchors with the same passage and quote that name items become one, the first as written, naming the items
    of all of them. Those that name no item become one too and stay beside it: the items with no anchor of their
    own still read that passage, so a copy naming one item does not take it from them."""
    merged, order = {}, []
    for anchor in anchors:
        key = (anchor.get("chunk_id"), anchor.get("quote"), anchor_items(anchor) is None)
        if key not in merged:
            merged[key] = (anchor, set())
            order.append(key)
        merged[key][1].update(anchor_items(anchor) or ())
    return [with_items(merged[key][0], merged[key][1]) for key in order]


def reindex_item_anchors(anchors: list, kept: list[int]) -> list:
    """A list field's anchors after some of its items are taken out: kept holds the old indexes of the items
    left, in order. An anchor names its items' new indexes and goes when it named only items taken out; an
    anchor that names no item stays."""
    new_index = {old: new for new, old in enumerate(kept)}
    out = []
    for anchor in anchors:
        items = anchor_items(anchor)
        if items is None:
            out.append(anchor)
        elif any(i in new_index for i in items):
            out.append(with_items(anchor, [new_index[i] for i in items if i in new_index]))
    return out


def add_item_anchors(anchors: list, new: list[dict], index: int, *, replace: bool = False) -> list:
    """A list field's anchors with new anchors for its item `index` (a repaired or added item). In a field
    whose anchors name items the new ones name this item, and replace takes the item's old ones off first;
    in an older field they stand for the whole field, as its others do, and replace puts them in place of
    all."""
    attributed = any(anchor_items(a) is not None for a in anchors)
    if not attributed:
        if replace:
            return [dict(a) for a in new]
        out = list(anchors)
        known = {(a.get("chunk_id"), a.get("quote")) for a in out if isinstance(a, dict)}
        for anchor in new:
            if (anchor.get("chunk_id"), anchor.get("quote")) not in known:
                out.append(dict(anchor))
                known.add((anchor.get("chunk_id"), anchor.get("quote")))
        return out
    out = []
    for anchor in anchors:
        items = anchor_items(anchor)
        if replace and items is not None and index in items:
            if items != [index]:
                out.append(with_items(anchor, [i for i in items if i != index]))
            continue
        out.append(anchor)
    return merge_item_anchors(out + [with_items(a, [index]) for a in new])

# System labels (section_page default, body comment, model fallback) follow the card's rough main
# language, so an English card gets no Chinese ones. Field content is never changed.
_HAN_RE = re.compile(r"[一-鿿]")
_KANA_RE = re.compile(r"[぀-ヿ]")


def detect_card_lang(field_values) -> str:
    """Only picks the language of system labels. The 20% threshold keeps an English card with a few Han
    characters English.
    """
    parts = []
    for v in field_values:
        parts.extend(v if isinstance(v, list) else [v])
    s = "".join(str(x) for x in parts)
    if _KANA_RE.search(s):
        return "ja"
    if not s:
        return "en"
    return "zh" if len(_HAN_RE.findall(s)) / len(s) >= 0.20 else "en"


# key_data labels are the system's, the content is in the source's language. The model uses these
# labels verbatim; distill._validate_key_data accepts the set of card_lang.
KEY_DATA_SAMPLE_SLOTS = ("group", "phase_time", "subprocess", "comparator")
KEY_DATA_STAT_SLOTS = ("stat_type", "n", "significance")
_KEY_DATA_LABELS = {
    "ja": {"group":"標本/対照群","phase_time":"段階/時点","subprocess":"部分過程","comparator":"比較対象","stat_type":"統計量の種類","n":"n","significance":"有意性","not_given":"記載なし"},
    "zh": {"group": "样本/对照组", "phase_time": "阶段·时段", "subprocess": "子过程",
           "comparator": "对照", "stat_type": "统计类型", "n": "n", "significance": "显著性",
           "not_given": "未给"},
    "en": {"group": "sample/control", "phase_time": "phase/time", "subprocess": "subprocess",
           "comparator": "comparator", "stat_type": "stat_type", "n": "n",
           "significance": "significance", "not_given": "Not given"},
}


def key_data_labels(lang: str) -> dict:
    return _KEY_DATA_LABELS.get(lang, _KEY_DATA_LABELS["en"])


# The body's placeholder comment, in the card's language; written by the system, not paper content.
_BODY_COMMENT = {
    "ja": "<!-- 本文: 原文に忠実な要約。構造化フィールド、key_data、比較・限界・用語の補助情報は frontmatter に保存。個人的な分析は KNOWLEDGE_FEEDBACK に属します。 -->\n",
    "zh": ("<!-- 正文区:纯人读忠实提要(结构化字段 + key_data + 三附属[比较上下文/局限展望/术语引用] 均在 frontmatter;"
           "三附属 Core 只抽存不投入使用)。个人分析归 KNOWLEDGE_FEEDBACK、不入卡。 -->\n"),
    "en": ("<!-- Body: human-readable faithful summary (structured fields + key_data + 3 auxiliaries "
           "[comparison / limitations-outlook / terms-citations] all in frontmatter; auxiliaries stored-only in Core). "
           "Personal analysis goes to KNOWLEDGE_FEEDBACK, not the card. -->\n"),
}


class _CardDumper(yaml.SafeDumper):
    """Writes long text (with line breaks) as a `|` block scalar, the schema's form for long text."""


def _str_representer(dumper, data):
    style = "|" if "\n" in data else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", data, style=style)


_CardDumper.add_representer(str, _str_representer)


def build_card(*, paper_id: str, title: str, data_ownership: str,
               fields: dict, by_field: dict, distill_model: str, distilled_at: str,
               schema_version: int, key_data: list | None = None,
               aux: dict | None = None) -> dict:
    """Only an entry's chunk_id is written, not its section_page (looked up from chunk_id when shown).
    aux: a dict writes the four extra blocks, empty ones too; None (that step failed) writes none.
    """
    card_language = detect_card_lang(fields.get(f) for f in CONTENT_FIELDS)
    unknown_field, unknown_number = unverified_marks(card_language)
    fm: dict = {"title": title}
    for f in CONTENT_FIELDS:
        fm[f] = fields[f]
    fm["source_anchor"] = {
        "paper_id": paper_id,
        "section_page": None,                      # the whole-card anchor of v1 cards, not the main one since v2
        "chunk_id": None,
        "by_field": {f: [dict(a) for a in by_field[f]] for f in CONTENT_FIELDS},
    }
    # Required (empty for a purely qualitative paper). Entries start unknown with the mark, until
    # grade_and_admit.
    fm["key_data"] = [{**dict(e), "credibility": CRED_UNKNOWN, "credibility_note": None, "danger": unknown_number}
                      for e in (key_data or [])]
    if aux is not None:
        fm["comparison_context"] = list(aux.get("comparison_context") or [])
        fm["author_limitations_outlook"] = (aux.get("author_limitations_outlook")
                                            or {"limitations": [], "outlook": []})
        fm["terms"] = list(aux.get("terms") or [])
        fm["citations"] = list(aux.get("citations") or [])
    fm["field_credibility"] = {f: {"credibility": CRED_UNKNOWN, "note": None, "danger": unknown_field}
                               for f in CONTENT_FIELDS}
    fm["completion_status"] = "pending_review"
    fm["omissions"] = []
    fm["review_status"] = "pending"                # not active yet; the card state step admits it
    fm["is_derived"] = False                       # always false for a paper card; derived entries belong to knowledge feedback
    fm["data_ownership"] = data_ownership          # from document intake
    fm["schema_version"] = schema_version
    fm["distill_model"] = distill_model            # the model the gateway reports it used
    fm["distilled_at"] = distilled_at              # local time with offset, to the minute; a redo writes a new one
    return fm


def write_card(card_path: Path, fm: dict, *, overwrite: bool = False) -> Path:
    if card_path.exists() and not overwrite:
        raise CardExistsError(f"[Card] 已存在、默认不覆盖: {card_path}(重蒸馏要覆盖须显式 overwrite=True)。")
    front = yaml.dump(fm, Dumper=_CardDumper, allow_unicode=True, sort_keys=False,
                      default_flow_style=False, width=10_000)
    lang = detect_card_lang([fm.get(f) for f in CONTENT_FIELDS])
    body = "---\n" + front + "---\n\n" + _BODY_COMMENT[lang]
    if overwrite:
        fd, temporary = tempfile.mkstemp(dir=card_path.parent, prefix=".card_publish_", suffix=".tmp")
        temporary_path = Path(temporary)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(body.encode("utf-8"))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary_path, card_path)
        finally:
            temporary_path.unlink(missing_ok=True)
    else:
        from memorive.documents.card_distillation.segmented_distill.publish import publish_bytes_no_clobber
        try:
            publish_bytes_no_clobber(card_path, body.encode("utf-8"))
        except FileExistsError as exc:
            raise CardExistsError(f"[Card] concurrently created: {card_path}") from exc
    return card_path


def read_field_credibility(fm: dict) -> dict:
    """Cards v1 to v4 have none: their six fields read as unknown, neither checked nor an error."""
    fc = fm.get("field_credibility")
    if isinstance(fc, dict):
        return fc
    return {f: {"credibility": CRED_UNKNOWN, "note": None, "danger": DANGER_UNKNOWN_FIELD} for f in CONTENT_FIELDS}


def apply_field_credibility(card_path: Path, field_cred: dict, key_data_cred: list) -> Path:
    """Writes the review's credibilities into a card, for grade_and_admit; the rest of the card stays, and
    review_status is the card state step's.
    field_cred: {field: {credibility, note}}; key_data_cred: [{credibility, note, danger}] in key_data
    order.
    """
    text = card_path.read_bytes().decode("utf-8")
    fences = list(_FENCE_RE.finditer(text))
    if len(fences) < 2 or fences[0].start() != 0:
        raise ValueError(f"卡片 frontmatter 非法(需独占一行 --- 开头 + 闭合): {card_path}")
    front = text[fences[0].end():fences[1].start()]
    body_from_2nd_fence = text[fences[1].start():]
    fm = yaml.safe_load(front)
    if not isinstance(fm, dict):
        raise ValueError(f"卡片 frontmatter 解析非 dict: {card_path}")
    fm["field_credibility"] = field_cred
    kd = fm.get("key_data")
    if isinstance(kd, list):
        for i, e in enumerate(kd):
            if not isinstance(e, dict):
                continue
            if i < len(key_data_cred):
                c = key_data_cred[i]
                e["credibility"] = c.get("credibility", CRED_UNKNOWN)
                e["credibility_note"] = c.get("note")
                e["danger"] = c.get("danger")
            else:                                      # out of range (should not happen): unknown, never without the mark
                e["credibility"] = CRED_UNKNOWN
                e["credibility_note"] = None
                e["danger"] = DANGER_UNKNOWN_KD
    new_front = yaml.dump(fm, Dumper=_CardDumper, allow_unicode=True, sort_keys=False,
                          default_flow_style=False, width=10_000)
    new_text = "---\n" + new_front + body_from_2nd_fence
    fd, tmp = tempfile.mkstemp(dir=card_path.parent, prefix=".cred_tmp_", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(new_text.encode("utf-8"))
        os.replace(tmp, card_path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError as error:
            # The temporary file stays beside the card; the write's own error is raised below.
            try:
                from memorive.platform.logs import log_error
                log_error("EVIDENCE_EXTRACTION", "卡片可信度写入失败后未能删除临时文件(临时文件留在卡片旁)",
                          context={"step": "apply_field_credibility", "error": type(error).__name__})
            except Exception:
                pass
        raise
    return card_path


def finalize_card_after_repair(
    card_path: Path,
    *,
    fields: dict,
    by_field: dict,
    key_data: list,
    field_credibility: dict,
    omissions: list,
    completion_status: str,
    comparison_credibility: list | None = None,
) -> Path:
    """The only writer of the final card after the review's repair. A payload that is incomplete or
    inconsistent leaves the card byte for byte as it was. comparison_credibility: [{credibility, note, danger}]
    in comparison_context order, written on each comparison as a key_data entry has it.
    """
    card_path = Path(card_path)
    if completion_status not in FINAL_COMPLETION_STATUSES:
        raise ValueError(f"unknown completion_status: {completion_status!r}")
    if not isinstance(omissions, list):
        raise ValueError("omissions must be a list")
    if (completion_status == "passed_with_omissions") != bool(omissions):
        raise ValueError("completion_status must match whether omissions exist")
    if not isinstance(fields, dict) or set(CONTENT_FIELDS) - set(fields):
        raise ValueError("fields must contain all core content fields")
    if not isinstance(by_field, dict) or set(CONTENT_FIELDS) - set(by_field):
        raise ValueError("by_field must contain all core content fields")
    if not isinstance(key_data, list):
        raise ValueError("key_data must be a list")
    if not isinstance(field_credibility, dict) or set(CONTENT_FIELDS) - set(field_credibility):
        raise ValueError("field_credibility must contain all core content fields")

    missing_locations = set()
    for field in CONTENT_FIELDS:
        value = fields[field]
        if field in LIST_FIELDS:
            if value is not None and (
                not isinstance(value, list)
                or any(not isinstance(item, str) or not item.strip() for item in value)
            ):
                raise ValueError(f"final field {field} must be null or a non-empty-string list")
            if value is None or value == []:
                missing_locations.add(f"by_field.{field}")
        else:
            if value is not None and (not isinstance(value, str) or not value.strip()):
                raise ValueError(f"final field {field} must be null or a non-empty string")
            if value is None:
                missing_locations.add(f"by_field.{field}")
        anchors = by_field[field]
        if not isinstance(anchors, list) or not all(isinstance(anchor, dict) for anchor in anchors):
            raise ValueError(f"final anchors for {field} must be an object list")

    omission_keys = set()
    omission_locations = set()
    required_omission_keys = {
        "paper_id",
        "location",
        "item_index",
        "disposition",
        "removed_value",
        "related_anchors",
        "attempts",
        "initial_report_id",
        "final_report_id",
    }
    for index, omission in enumerate(omissions):
        if not isinstance(omission, dict) or required_omission_keys - set(omission):
            raise ValueError(f"omissions[{index}] is missing required audit keys")
        location = omission["location"]
        item_index = omission["item_index"]
        if not isinstance(location, str) or not location:
            raise ValueError(f"omissions[{index}].location must be non-empty")
        if not isinstance(item_index, int) or isinstance(item_index, bool) or item_index < 0:
            raise ValueError(f"omissions[{index}].item_index must be a non-negative integer")
        if not isinstance(omission["paper_id"], str) or not omission["paper_id"].strip():
            raise ValueError(f"omissions[{index}].paper_id must be non-empty")
        anchors = omission["related_anchors"]
        if not isinstance(anchors, list) or any(not isinstance(anchor, dict) for anchor in anchors):
            raise ValueError(f"omissions[{index}].related_anchors must be an object list")
        attempts = omission["attempts"]
        # New records name roles. Older shapes are accepted without rewriting their counters or claiming
        # that a particular model was used.
        accepted_attempt_keys = (
            {"initial_review_calls", "repair_calls", "targeted_review_calls"},
            {"initial_review_calls", "deepseek_repair_calls", "targeted_review_calls"},
            {"sonnet_initial_review_calls", "deepseek_repair_calls", "sonnet_targeted_review_calls"},
        )
        if not isinstance(attempts, dict) or set(attempts) not in accepted_attempt_keys:
            raise ValueError(f"omissions[{index}].attempts has an invalid shape")
        if any(
            not isinstance(value, int) or isinstance(value, bool) or value < 0
            for value in attempts.values()
        ):
            raise ValueError(f"omissions[{index}].attempts values must be non-negative integers")
        key = (location, item_index)
        if key in omission_keys:
            raise ValueError(f"duplicate omission target: {key}")
        omission_keys.add(key)
        omission_locations.add(location)
    if not missing_locations.issubset(omission_locations):
        raise ValueError("every fully missing core field must have an omission tombstone")

    text = card_path.read_bytes().decode("utf-8")
    fences = list(_FENCE_RE.finditer(text))
    if len(fences) < 2 or fences[0].start() != 0:
        raise ValueError(f"卡片 frontmatter 非法(需独占一行 --- 开头 + 闭合): {card_path}")
    front = text[fences[0].end():fences[1].start()]
    body_from_2nd_fence = text[fences[1].start():]
    fm = yaml.safe_load(front)
    if not isinstance(fm, dict):
        raise ValueError(f"卡片 frontmatter 解析非 dict: {card_path}")

    for field in CONTENT_FIELDS:
        fm[field] = fields[field]
    source_anchor = fm.get("source_anchor")
    if not isinstance(source_anchor, dict):
        raise ValueError("source_anchor must be an object")
    source_anchor["by_field"] = {field: [dict(anchor) for anchor in by_field[field]] for field in CONTENT_FIELDS}
    fm["key_data"] = [dict(item) for item in key_data]
    comparisons = fm.get("comparison_context")
    if comparison_credibility is not None and isinstance(comparisons, list):
        if len(comparison_credibility) != len(comparisons):
            raise ValueError("comparison_credibility must name every comparison")
        for entry, check in zip(comparisons, comparison_credibility):
            if isinstance(entry, dict):
                if "additional_anchor" in check:
                    entry.setdefault("anchors", []).append(dict(check["additional_anchor"]))
                entry.update(credibility=check["credibility"], credibility_note=check.get("note"),
                             danger=check.get("danger"))
    fm["field_credibility"] = field_credibility
    fm["completion_status"] = completion_status
    fm["omissions"] = omissions
    fm["schema_version"] = CARD_SCHEMA_VERSION

    new_front = yaml.dump(
        fm,
        Dumper=_CardDumper,
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
        width=10_000,
    )
    new_text = "---\n" + new_front + body_from_2nd_fence
    fd, tmp = tempfile.mkstemp(dir=card_path.parent, prefix=".repair_tmp_", suffix=".tmp")
    tmp_path = Path(tmp)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(new_text.encode("utf-8"))
        tmp_text = tmp_path.read_bytes().decode("utf-8")
        tmp_fences = list(_FENCE_RE.finditer(tmp_text))
        if len(tmp_fences) < 2:
            raise ValueError("temporary repaired Card lost frontmatter fences")
        tmp_fm = yaml.safe_load(tmp_text[tmp_fences[0].end():tmp_fences[1].start()])
        if not isinstance(tmp_fm, dict) or tmp_fm.get("completion_status") != completion_status:
            raise ValueError("temporary repaired Card failed post-write verification")
        os.replace(tmp_path, card_path)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError as error:
            # The temporary file stays beside the card; the write's own error is raised below.
            try:
                from memorive.platform.logs import log_error
                log_error("EVIDENCE_EXTRACTION", "返修后的卡片写入失败后未能删除临时文件(临时文件留在卡片旁)",
                          context={"step": "finalize_card_after_repair", "error": type(error).__name__})
            except Exception:
                pass
        raise
    return card_path
