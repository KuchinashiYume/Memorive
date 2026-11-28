"""Parses the transcription check's reply; real models and test doubles share it. Two shapes: the plain
{violations: [{rule, quote, detail}]} (the default, used by tests) and, with require_evidence=True
(production), card_quote, source_quote and evidence_relation, from which the parser builds detail.
Any bad reply raises DecisionError and never counts as no violations. Only the shape is checked
here; transcription.py checks the quotes.
"""
from __future__ import annotations

import json
import re

from memorive.documents.card_states import DecisionError
from memorive.documents.card_distillation.distill import _first_json_object

_VALID_RULES = frozenset(f"R{i}" for i in range(1, 10))
_EVIDENCE_RELATIONS = frozenset({
    "direct_conflict",
    "explicit_omission",
    "missing_from_given_chunks",
})
_FENCE_RE = re.compile(r"\A\s*```(?:json)?\s*|\s*```\s*\Z", re.I)  # a ```json fence is allowed


def _reject_dup_keys(pairs):
    """Plain json keeps the last of repeated keys, so {"violations": [real], "violations": []} would pass."""
    seen = {}
    for k, v in pairs:
        if k in seen:
            raise ValueError(f"duplicate key {k!r}")
        seen[k] = v
    return seen


def parse_violations(response_text, *, require_evidence: bool = False) -> list:
    if not isinstance(response_text, str) or not response_text.strip():
        raise DecisionError("回原文复核响应为空 / 非字符串(不当无违规)")
    body = _FENCE_RE.sub("", response_text.strip()).strip()
    # Some models add prose after the object, so only the first balanced object is parsed (the reply must
    # still start with it).
    obj_text = _first_json_object(body)
    if obj_text is None:
        obj_text = body
    # A later '{' makes the reply bad: a second violations object could hide there, and a plain character
    # test cannot be fooled by escapes or unclosed strings. Prose with a stray '{' is refused too.
    elif "{" in body[body.find(obj_text) + len(obj_text):]:
        raise DecisionError("回原文复核响应在首个 JSON 对象后仍含 '{'(疑多对象 / 真违规被遮蔽),不当无违规")
    try:
        data = json.loads(obj_text, object_pairs_hook=_reject_dup_keys)
    except (json.JSONDecodeError, ValueError, RecursionError) as e:  # ValueError covers _reject_dup_keys; RecursionError deep nesting
        raise DecisionError(f"回原文复核响应非合法 JSON / 含重复键:{e}(不当无违规)") from e
    # The top level must be exactly {"violations": ...}: another or look-alike key could carry the real
    # violations.
    if not isinstance(data, dict) or set(data.keys()) != {"violations"}:
        raise DecisionError("回原文复核响应顶层须恰为 {'violations':[...]}、无其它 / 重复键(不当无违规)")
    vlist = data["violations"]
    if not isinstance(vlist, list):
        raise DecisionError("violations 非列表(不当无违规)")
    out = []
    for i, v in enumerate(vlist):
        if not isinstance(v, dict):
            raise DecisionError(f"violations[{i}] 非对象")
        if require_evidence:
            expected = {"rule", "card_quote", "source_quote", "evidence_relation"}
            if set(v.keys()) != expected:
                raise DecisionError(
                    f"violations[{i}] evidence 模式须恰含 {sorted(expected)}，"
                    f"得 {sorted(v.keys())}"
                )
        rule = v.get("rule")
        if not isinstance(rule, str) or rule not in _VALID_RULES:   # isinstance first: a list or dict would make `in frozenset` raise
            raise DecisionError(f"violations[{i}].rule 非法(须 R1–R9,得 {rule!r})")
        if require_evidence:
            card_quote = v.get("card_quote")
            if not isinstance(card_quote, str) or not card_quote:
                raise DecisionError(f"violations[{i}].card_quote 须为非空字符串")
            relation = v.get("evidence_relation")
            if not isinstance(relation, str) or relation not in _EVIDENCE_RELATIONS:
                raise DecisionError(
                    f"violations[{i}].evidence_relation 非法(得 {relation!r})"
                )
            source_quote = v.get("source_quote")
            if relation in {"direct_conflict", "explicit_omission"}:
                if not isinstance(source_quote, str) or not source_quote:
                    raise DecisionError(
                        f"violations[{i}] {relation} 的 source_quote 须为非空字符串"
                    )
                if relation == "direct_conflict":
                    detail = (
                        f"{rule}·双侧逐字证据冲突；"
                        f"卡片摘录:{card_quote}；原文摘录:{source_quote}"
                    )
                else:
                    detail = (
                        f"{rule}·双侧逐字证据显示关键内容遗漏；"
                        f"卡片摘录:{card_quote}；完整原文摘录:{source_quote}"
                    )
            elif source_quote is not None:
                raise DecisionError(
                    f"violations[{i}] missing_from_given_chunks 的 source_quote 必须为 null"
                )
            else:
                detail = (
                    "疑锚点归位·仅当前给定 chunks 未见，不能证明全篇不存在；"
                    f"卡片摘录:{card_quote}"
                )
            out.append({
                "rule": rule,
                "card_quote": card_quote,
                "source_quote": source_quote,
                "evidence_relation": relation,
                "detail": detail.strip(),
            })
            continue
        detail = v.get("detail")
        if not isinstance(detail, str) or not detail.strip():
            raise DecisionError(f"violations[{i}].detail 空 / 非字符串")
        quote = v.get("quote")
        if quote is not None and not isinstance(quote, str):
            raise DecisionError(f"violations[{i}].quote 须为字符串或缺省")
        out.append({"rule": rule, "quote": quote, "detail": detail.strip()})   # quote is stored, not checked
    return out
