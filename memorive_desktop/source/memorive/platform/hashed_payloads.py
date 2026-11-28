"""Payloads carrying their own content hash (jcs.py's typed RFC 8785 SHA-256) and the checks on them,
used by ranking, knowledge feedback, refinement, the registry, card states, exam scoring and model
routing.

FieldVectorError and ContractViolation keep the names the field-vector code wrote into its receipts.
This ContractViolation is not platform.errors.ContractViolation. research/ranking/errors.py and
contracts.py import these names back, so their callers see the same classes.
"""

from __future__ import annotations

import re
import unicodedata
from copy import deepcopy
from typing import Any, Mapping

from memorive.platform.jcs import canonical_json_bytes, sha256_bytes, typed_payload_hash


_SHA256_RE = re.compile(r"^[0-9A-F]{64}$")
_HASH_KEYS = {"algorithm", "hash_kind", "scope", "value"}


class FieldVectorError(RuntimeError):
    """The context must be safe to show."""

    code = "FIELD_VECTOR_ERROR"

    def __init__(self, message: str, *, context: Mapping[str, Any] | None = None) -> None:
        super().__init__(message)
        self.context = deepcopy(dict(context or {}))

    def to_issue(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": str(self),
            "context": deepcopy(self.context),
        }


class ContractViolation(FieldVectorError):
    code = "BLOCKED_FIELD_CONTRACT_CONFLICT"


def _mapping(value: Any, field_name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ContractViolation(f"{field_name} must be an object")
    return value


def _exact_keys(value: Mapping[str, Any], expected: set[str], field_name: str) -> None:
    actual = set(value)
    if actual != expected:
        raise ContractViolation(
            f"{field_name} keys must match the frozen exact set",
            context={
                "missing_keys": sorted(expected - actual),
                "unexpected_keys": sorted(actual - expected),
            },
        )


def require_non_empty_string(value: Any, field_name: str) -> str:
    """Not normalized: the bytes are part of identities."""

    if not isinstance(value, str) or not value:
        raise ContractViolation(f"{field_name} must be a non-empty string")
    if value != value.strip():
        raise ContractViolation(f"{field_name} must not have edge whitespace")
    for char in value:
        if unicodedata.category(char) in {"Cc", "Cf", "Cs", "Zl", "Zp"}:
            raise ContractViolation(f"{field_name} contains a forbidden Unicode character")
    return value


def require_sha256(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not _SHA256_RE.fullmatch(value):
        raise ContractViolation(f"{field_name} must be uppercase SHA-256 hex")
    return value


def validate_hash_descriptor(value: Any, field_name: str) -> dict[str, str]:
    descriptor = deepcopy(dict(_mapping(value, field_name)))
    _exact_keys(descriptor, _HASH_KEYS, field_name)
    if descriptor["algorithm"] != "sha256":
        raise ContractViolation(f"{field_name}.algorithm must be sha256")
    if descriptor["hash_kind"] != "rfc8785_jcs_sha256":
        raise ContractViolation(f"{field_name}.hash_kind must be rfc8785_jcs_sha256")
    if descriptor["scope"] != "PAYLOAD_EXCLUDING_CONTENT_HASH":
        raise ContractViolation(
            f"{field_name}.scope must be PAYLOAD_EXCLUDING_CONTENT_HASH"
        )
    require_sha256(descriptor["value"], f"{field_name}.value")
    return descriptor


def make_stable_id(prefix: str, identity_payload: Mapping[str, Any]) -> str:
    require_non_empty_string(prefix, "prefix")
    payload = deepcopy(dict(_mapping(identity_payload, "identity_payload")))
    return prefix + sha256_bytes(canonical_json_bytes(payload))


def make_hashed_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    result = deepcopy(dict(_mapping(payload, "payload")))
    if "content_hash" in result:
        raise ContractViolation("payload already contains content_hash")
    result["content_hash"] = typed_payload_hash(result)
    return result


def verify_hashed_payload(
    payload: Mapping[str, Any], field_name: str = "payload"
) -> dict[str, Any]:
    """The hash is not recomputed: the object is the app's own data, and a value corrected by hand must
    stay readable.
    """

    value = deepcopy(dict(_mapping(payload, field_name)))
    if "content_hash" not in value:
        raise ContractViolation(f"{field_name}.content_hash is required")
    validate_hash_descriptor(value["content_hash"], f"{field_name}.content_hash")
    return value
