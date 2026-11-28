"""Checks shared by the structural shadow ranking steps (aggregation, candidate_union, counterevidence,
derived_penalty). validate_retrieval_policy_snapshot checks what a step reads without checking: the
provider tables, channel caps and content_hash. Steps check their own numbers, and derived_penalty
its policy. Other snapshot fields, switches such as activation_authorized included, are carried
along unread. Other modules use the require_* helpers.
"""

from __future__ import annotations

import math
import re
from copy import deepcopy
from typing import Any, Mapping, Sequence

from memorive.research.ranking.contracts import require_non_empty_string, verify_hashed_payload
from memorive.research.ranking.errors import ContractViolation


_FORBIDDEN_FIELD_TOKENS = (
    "gold",
    "oracle",
    "answerkey",
    "expectedanswer",
    "holdout",
    "nonce",
    "scorer",
)


def _mapping(value: Any, field_name: str) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise ContractViolation(f"{field_name} must be an object")
    return deepcopy(dict(value))


def require_exact_keys(
    value: Mapping[str, Any], expected: set[str], field_name: str
) -> None:
    actual = set(value)
    if actual != expected:
        raise ContractViolation(
            f"{field_name} keys must match the frozen exact set",
            context={
                "missing_keys": sorted(expected - actual),
                "unexpected_keys": sorted(actual - expected),
            },
        )


def require_boolean(value: Any, field_name: str) -> bool:
    if not isinstance(value, bool):
        raise ContractViolation(f"{field_name} must be a boolean")
    return value


def require_finite_number(
    value: Any,
    field_name: str,
    *,
    minimum: float | None = None,
    maximum: float | None = None,
) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ContractViolation(f"{field_name} must be a finite number")
    number = float(value)
    if not math.isfinite(number):
        raise ContractViolation(f"{field_name} must be a finite number")
    if minimum is not None and number < minimum:
        raise ContractViolation(f"{field_name} must be >= {minimum}")
    if maximum is not None and number > maximum:
        raise ContractViolation(f"{field_name} must be <= {maximum}")
    return number


def require_string_list(
    value: Any,
    field_name: str,
    *,
    allow_empty: bool,
    sorted_required: bool = True,
) -> list[str]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise ContractViolation(f"{field_name} must be an array")
    result = [require_non_empty_string(item, f"{field_name}[]") for item in value]
    if not allow_empty and not result:
        raise ContractViolation(f"{field_name} must not be empty")
    if len(result) != len(set(result)):
        raise ContractViolation(f"{field_name} must not contain duplicates")
    if sorted_required and result != sorted(result):
        raise ContractViolation(f"{field_name} must use canonical ascending order")
    return result


def reject_scorer_or_oracle_fields(
    value: Any, field_name: str = "payload"
) -> None:
    """Key names at every depth, normalized to ASCII letters and digits; values are not scanned."""

    if isinstance(value, Mapping):
        for key, child in value.items():
            if not isinstance(key, str):
                raise ContractViolation(f"{field_name} has a non-string object key")
            normalized = re.sub(r"[^a-z0-9]", "", key.casefold())
            if any(token in normalized for token in _FORBIDDEN_FIELD_TOKENS):
                raise ContractViolation(
                    f"{field_name} contains a forbidden evaluator/private field",
                    context={"field_path": f"{field_name}.{key}"},
                )
            if isinstance(child, str) and any(
                marker in normalized for marker in ("locator", "ref", "path", "uri")
            ):
                normalized_value = re.sub(r"[^a-z0-9]", "", child.casefold())
                if any(token in normalized_value for token in _FORBIDDEN_FIELD_TOKENS):
                    raise ContractViolation(
                        f"{field_name} contains a forbidden evaluator/private locator",
                        context={"field_path": f"{field_name}.{key}"},
                    )
            reject_scorer_or_oracle_fields(child, f"{field_name}.{key}")
    elif isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        for ordinal, child in enumerate(value):
            reject_scorer_or_oracle_fields(child, f"{field_name}[{ordinal}]")
    elif isinstance(value, str):
        normalized_path = re.sub(r"[^a-z0-9]", "", field_name.casefold())
        if any(marker in normalized_path for marker in ("locator", "ref", "path", "uri")):
            normalized_value = re.sub(r"[^a-z0-9]", "", value.casefold())
            if any(token in normalized_value for token in _FORBIDDEN_FIELD_TOKENS):
                raise ContractViolation(
                    f"{field_name} contains a forbidden evaluator/private reference"
                )


def validate_derived_penalty_policy(value: Any) -> dict[str, Any]:
    result = _mapping(value, "derived_penalty_policy")
    require_non_empty_string(result.get("policy_version"), "derived_penalty_policy.policy_version")
    penalties = _mapping(result.get("type_penalties"), "derived_penalty_policy.type_penalties")
    if not penalties:
        raise ContractViolation("derived_penalty_policy.type_penalties must not be empty")
    for name, penalty in penalties.items():
        require_finite_number(penalty, f"derived_penalty_policy.type_penalties.{name}", minimum=0.0, maximum=1.0)
    allowlist = result.get("override_event_allowlist")
    if not isinstance(allowlist, Sequence) or isinstance(allowlist, (str, bytes)):
        raise ContractViolation("derived_penalty_policy.override_event_allowlist must be an array")
    for ordinal, item in enumerate(allowlist):
        entry = _mapping(item, f"derived_penalty_policy.override_event_allowlist[{ordinal}]")
        require_non_empty_string(entry.get("event_locator"),
                                 f"derived_penalty_policy.override_event_allowlist[{ordinal}].event_locator")
        if "event_hash" not in entry:
            raise ContractViolation(f"derived_penalty_policy.override_event_allowlist[{ordinal}].event_hash is required")
    return result


def validate_retrieval_policy_snapshot(snapshot: Mapping[str, Any]) -> dict[str, Any]:
    result = _mapping(snapshot, "retrieval_policy_snapshot")
    providers = _mapping(result.get("provider_policy"), "provider_policy")
    for table in ("provider_versions", "normalization_profiles", "weights"):
        _mapping(providers.get(table), f"provider_policy.{table}")
    aggregation = _mapping(result.get("aggregation_policy"), "aggregation_policy")
    channel_caps = _mapping(aggregation.get("channel_caps"), "aggregation_policy.channel_caps")
    for channel, cap in channel_caps.items():
        if isinstance(cap, bool) or not isinstance(cap, int) or cap < 1:
            raise ContractViolation("aggregation_policy channel caps must be positive integers")
    return verify_hashed_payload(result, "retrieval_policy_snapshot")


__all__ = [
    "reject_scorer_or_oracle_fields",
    "require_boolean",
    "require_exact_keys",
    "require_finite_number",
    "require_string_list",
    "validate_derived_penalty_policy",
    "validate_retrieval_policy_snapshot",
]
