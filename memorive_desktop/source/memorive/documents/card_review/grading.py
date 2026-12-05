"""Graded admission: the review's findings become a credibility for each field and key_data entry, and
the card becomes active carrying them. The review has false positives, so a finding never removes a
card.
- verified: checked, no violation; the only one that may be cited directly (danger None)
- anchor_uncertain: the content is probably elsewhere in the source
- flagged: a real violation (wording or number changed, generalized, added content)
- unknown: not checked; never verified, since no violation found is not the same as checked
Everything not verified carries a mark; admitting is safe only because the marks are clear. It never
edits the card's content or the analysis.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from memorive.platform.logs import log_reason
from memorive.documents.card_states import ACTIVE, DecisionError, Trigger, transition
from memorive.documents.card_distillation.card import (CONTENT_FIELDS, CRED_ANCHOR_UNCERTAIN, CRED_FLAGGED, CRED_UNKNOWN,
                             CRED_VERIFIED, apply_field_credibility, detect_card_lang,
                             unverified_marks)

from memorive.documents.card_review.mechanical import _read_frontmatter
from memorive.documents.card_review.errors import BatchContractExhausted
from memorive.documents.card_review.transcription import transcription_verify

_VALID_RULES = frozenset(f"R{i}" for i in range(1, 10))
_ANCHOR_MARK = "疑锚点归位"   # the v2 prompt's mark for "the content is probably elsewhere in the source" (only this one counts)
_BATCH_ITEM_PREFIX_RE = re.compile(r"^item_index=\d+\s*[；;]\s*")


def _is_anchor_uncertain(p) -> bool:
    """Only R8 with a detail that starts with the mark: a real R9 number error, or a real R8 that mentions
    it later, is not downgraded. Any variation counts as flagged, the safe side.
    """
    detail = (getattr(p, "detail", "") or "").strip()
    detail = _BATCH_ITEM_PREFIX_RE.sub("", detail, count=1)
    return getattr(p, "kind", None) == "R8" and detail.startswith(_ANCHOR_MARK)


def _r_problems(problems):
    """Warnings such as malformed_subject do not change a credibility."""
    return [p for p in problems if getattr(p, "kind", None) in _VALID_RULES]


def _classify(rprobs):
    reals = [p for p in rprobs if not _is_anchor_uncertain(p)]
    anchors = [p for p in rprobs if _is_anchor_uncertain(p)]
    if reals:
        chosen, cred = reals, CRED_FLAGGED
    elif anchors:
        chosen, cred = anchors, CRED_ANCHOR_UNCERTAIN
    else:
        return CRED_VERIFIED, None
    note = " ‖ ".join(f"[{p.kind}] {(p.detail or '')[:160]}" for p in chosen[:5])
    return cred, note


@dataclass(frozen=True)
class AdmitResult:
    """What grade_and_admit returns; outcome is active or escalated."""
    outcome: str
    attempts: int
    report_id: str | None = None
    field_credibility: dict | None = None
    key_data_credibility: list | None = None


def _mark(cred, rp, note: str, *, numeric: bool, language: str = "zh"):
    """The warning on a field or number, in the card's language: an English paper's card must not gain Chinese
    the paper does not have (delivery checks that)."""
    if cred == CRED_UNKNOWN:                                # the same mark text the card writer uses
        return unverified_marks(language)[1 if numeric else 0]
    if cred == CRED_FLAGGED:
        rules = ",".join(sorted({p.kind for p in rp if not _is_anchor_uncertain(p)}))
        if language == "en":
            return f"⚠⚠ This {'value' if numeric else 'field'} breaks the source ({rules}); check the source before citing. Check: {note}"
        if language == "ja":
            return f"⚠⚠ この{'数値' if numeric else '項目'}は原文と食い違います（{rules}）。引用前に原文を確認してください。判定: {note}"
        what = "数值" if numeric else "该字段"
        return f"⚠⚠ {what}经 EVIDENCE_REVIEW 异源判有真违规({rules})·勿直接引·须核原文 ── EVIDENCE_REVIEW 判词:{note}"
    if cred == CRED_ANCHOR_UNCERTAIN:
        if language == "en":
            return f"⚠ This {'value' if numeric else 'field'} is probably elsewhere in the source; check the source before citing. {note}"
        if language == "ja":
            return f"⚠ この{'数値' if numeric else '項目'}は原文の別の箇所にある可能性があります。引用前に原文を確認してください。{note}"
        what = "数值" if numeric else "该字段"
        return f"⚠ {what} EVIDENCE_REVIEW 疑锚点归位·未能在本块证实·勿直接引·须核原文 ── {note}"
    return None


def _grade_one(cred_or_none, rp, note, *, numeric, language="zh"):
    cred, note = (CRED_UNKNOWN, None) if cred_or_none is None else (cred_or_none, note)
    return {"credibility": cred, "note": note, "danger": _mark(cred, rp, note, numeric=numeric, language=language)}


def _card_language(fm) -> str:
    return detect_card_lang(fm.get(f) for f in CONTENT_FIELDS) if isinstance(fm, dict) else "zh"


def grade_from_report(rep, key_data_count: int, *, language: str = "zh"):
    """Only locations in rep.checked_locations (a prompt was really sent) are graded; the rest are unknown,
    never verified. language: the card's (detect_card_lang), for the warnings.
    """
    problems = list(getattr(rep, "problems", []) or [])
    checked = set(getattr(rep, "checked_locations", None) or [])
    field_cred = {}
    for f in CONTENT_FIELDS:
        if f"by_field.{f}" not in checked:
            field_cred[f] = _grade_one(None, [], None, numeric=False, language=language)
            continue
        rp = _r_problems([p for p in problems if getattr(p, "field", None) == f])
        cred, note = _classify(rp)
        field_cred[f] = _grade_one(cred, rp, note, numeric=False, language=language)
    kd_cred = []
    for i in range(key_data_count):
        loc = f"key_data[{i}]"
        if loc not in checked:
            kd_cred.append(_grade_one(None, [], None, numeric=True, language=language))
            continue
        rp = _r_problems([p for p in problems if getattr(p, "location", None) == loc])
        cred, note = _classify(rp)
        kd_cred.append(_grade_one(cred, rp, note, numeric=True, language=language))
    return field_cred, kd_cred


def admit_unreviewed(card_path, **_ignored) -> AdmitResult:
    """The card check (workflow node 04) is turned off: every field and entry is unknown and marked, and the
    card becomes active. workflow/executor.py passes this in place of the review.
    """
    card_path = Path(card_path)
    fm = _read_frontmatter(card_path)
    kd = fm.get("key_data") if isinstance(fm, dict) else None
    unchecked = type("Unchecked", (), {"problems": [], "checked_locations": []})()
    field_cred, kd_cred = grade_from_report(unchecked, len(kd) if isinstance(kd, list) else 0, language=_card_language(fm))
    apply_field_credibility(card_path, field_cred, kd_cred)
    reason = "卡片核对（04）已关闭：没有核对，各字段都标为未核，不能直接引用"
    transition(card_path, ACTIVE, trigger=Trigger.GRADED_ADMIT, reason=reason)
    log_reason("EVIDENCE_REVIEW", "admit_unreviewed", reason, event_category="verify", target=str(card_path))
    return AdmitResult(outcome="active", attempts=0, field_credibility=field_cred, key_data_credibility=kd_cred)


def grade_and_admit(card_path, *, call_verify=None, region_check=None, escalate_after=2) -> AdmitResult:
    """Runs the transcription check and moves the card from pending to active. DecisionErrors up to the
    limit give outcome='escalated' and the card stays pending; a bad reply never counts as no violations.
    call_verify and region_check can be injected by tests.
    """
    card_path = Path(card_path)
    consecutive = 0
    while True:
        try:
            rep = transcription_verify(
                card_path,
                call_verify=call_verify,
                region_check=region_check,
                bypass_cache=consecutive > 0,
            )
            break
        except BatchContractExhausted as e:
            log_reason(
                "EVIDENCE_REVIEW",
                "grade_and_admit_contract_exhausted",
                f"EVIDENCE_REVIEW 阶段技术输出契约已完成唯一重试仍失败；不再整卡重跑，升级人工:{e}",
                event_category="verify",
                target=str(card_path),
            )
            return AdmitResult(outcome="escalated", attempts=consecutive + 1)
        except DecisionError as e:
            consecutive += 1
            log_reason("EVIDENCE_REVIEW", "grade_and_admit_rerun",
                       f"EVIDENCE_REVIEW 校核环节失败第 {consecutive} 次(灾难·可重跑):{e}",
                       event_category="verify", target=str(card_path))
            if consecutive >= escalate_after:
                log_reason("EVIDENCE_REVIEW", "grade_and_admit_escalate",
                           f"EVIDENCE_REVIEW 连错 {consecutive} 次达阈值 {escalate_after},升级人工(卡留 pending、**不 admit**)",
                           event_category="verify", target=str(card_path))
                return AdmitResult(outcome="escalated", attempts=consecutive)
            continue
    # Nothing was really checked: _classify([]) would call every field verified, so the card is escalated
    # and stays pending.
    if getattr(rep, "checked_count", 0) <= 0:
        log_reason("EVIDENCE_REVIEW", "grade_and_admit_escalate",
                   f"EVIDENCE_REVIEW 真核过 subject 数=0(锚点全断 / 缺 chunk / needs_review 全 false),verified 不可信,"
                   f"升级人工(卡留 pending、**不 admit**);report={rep.report_id}",
                   event_category="verify", target=str(card_path))
        return AdmitResult(outcome="escalated", attempts=consecutive + 1, report_id=rep.report_id)
    fm = _read_frontmatter(card_path)
    kd = fm.get("key_data") if isinstance(fm, dict) else None
    field_cred, kd_cred = grade_from_report(rep, len(kd) if isinstance(kd, list) else 0, language=_card_language(fm))
    apply_field_credibility(card_path, field_cred, kd_cred)      # writes the credibilities only, never the field values
    flagged_fields = [f for f, c in field_cred.items() if c["credibility"] == CRED_FLAGGED]
    unknown_fields = [f for f, c in field_cred.items() if c["credibility"] == CRED_UNKNOWN]
    flagged_kd = sum(1 for c in kd_cred if c["credibility"] == CRED_FLAGGED)
    unknown_kd = sum(1 for c in kd_cred if c["credibility"] == CRED_UNKNOWN)
    reason = (f"分级信任准入:EVIDENCE_REVIEW 判 → 卡带 per-field 信用档进 active(不整卡 quarantine);report={rep.report_id}; "
              f"flagged字段={flagged_fields or '无'} flagged_kd={flagged_kd}; "
              f"未核unknown字段={unknown_fields or '无'} unknown_kd={unknown_kd}(带⚠标·非verified·勿直接引)")
    transition(card_path, ACTIVE, trigger=Trigger.GRADED_ADMIT, reason=reason)
    log_reason("EVIDENCE_REVIEW", "grade_and_admit", reason, event_category="verify", target=str(card_path))
    return AdmitResult(outcome="active", attempts=consecutive + 1, report_id=rep.report_id,
                       field_credibility=field_cred, key_data_credibility=kd_cred)
