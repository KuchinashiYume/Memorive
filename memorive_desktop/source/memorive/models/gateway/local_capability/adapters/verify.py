"""The verification role of the local capability broker: its adapter and the check of a reply.

A reply gives findings with a severity, a verdict, and whether it only checked the structure. The
caller supplies the function that runs the model (see adapters/__init__.py).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from memorive.models.gateway.local_capability.errors import ContractViolation
from memorive.models.gateway.local_capability.types import LogicalRole
from memorive.models.gateway.local_capability.adapters import InjectedRoleAdapter, Runner


def validate_verify_output(value: Mapping[str, Any]) -> None:
    if not isinstance(value.get("findings"), list):
        raise ContractViolation("VERIFY_FINDINGS_MISSING")
    if value.get("verdict") not in {"PASS", "FAIL", "NOT_ASSESSED"}:
        raise ContractViolation("VERIFY_VERDICT_INVALID")
    if not isinstance(value.get("structural_only"), bool):
        raise ContractViolation("VERIFY_INDEPENDENCE_CLASSIFICATION_MISSING")
    for finding in value["findings"]:
        if not isinstance(finding, Mapping) or finding.get("severity") not in {"INFO", "LOW", "MEDIUM", "HIGH"}:
            raise ContractViolation("VERIFY_FINDING_INVALID")


class VerifyAdapter(InjectedRoleAdapter):
    logical_role = LogicalRole.LOCAL_VERIFY

    def __init__(self, runner: Runner) -> None:
        super().__init__(runner, validate_verify_output)
