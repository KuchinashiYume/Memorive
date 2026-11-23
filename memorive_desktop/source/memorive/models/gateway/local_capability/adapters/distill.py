"""The distillation role of the local capability broker: its adapter and the check of a reply.

A reply gives facts, the source they come from and an uncertainty between 0 and 1. The caller
supplies the function that runs the model (see adapters/__init__.py).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from memorive.models.gateway.local_capability.errors import ContractViolation
from memorive.models.gateway.local_capability.types import LogicalRole
from memorive.models.gateway.local_capability.adapters import InjectedRoleAdapter, Runner


def validate_distill_output(value: Mapping[str, Any]) -> None:
    if not isinstance(value.get("facts"), list):
        raise ContractViolation("DISTILL_FACTS_MISSING")
    if not isinstance(value.get("source_identity"), str) or not value["source_identity"]:
        raise ContractViolation("DISTILL_SOURCE_IDENTITY_MISSING")
    uncertainty = value.get("uncertainty")
    if not isinstance(uncertainty, int | float) or isinstance(uncertainty, bool) or not 0 <= uncertainty <= 1:
        raise ContractViolation("DISTILL_UNCERTAINTY_INVALID")


class DistillAdapter(InjectedRoleAdapter):
    logical_role = LogicalRole.LOCAL_DISTILL

    def __init__(self, runner: Runner) -> None:
        super().__init__(runner, validate_distill_output)
