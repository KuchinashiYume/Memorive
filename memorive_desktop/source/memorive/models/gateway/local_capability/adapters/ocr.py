"""The OCR role of the local capability broker: its adapter and the check of a reply.

A reply gives the text, at least one anchor with its source, and diagnostics. The caller supplies the
function that runs the model (see adapters/__init__.py). OCR of a document in the workflow is
memorive/documents/processing/engines/model_gateway_ocr_engine.py.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from memorive.models.gateway.local_capability.errors import ContractViolation
from memorive.models.gateway.local_capability.types import LogicalRole
from memorive.models.gateway.local_capability.adapters import InjectedRoleAdapter, Runner


def validate_ocr_output(value: Mapping[str, Any]) -> None:
    if not isinstance(value.get("transcription"), str):
        raise ContractViolation("OCR_TRANSCRIPTION_MISSING")
    anchors = value.get("anchors")
    if not isinstance(anchors, list) or not anchors:
        raise ContractViolation("OCR_ANCHORS_MISSING")
    if any(not isinstance(row, Mapping) or not row.get("source_id") for row in anchors):
        raise ContractViolation("OCR_ANCHOR_INVALID")
    if not isinstance(value.get("diagnostics"), Mapping):
        raise ContractViolation("OCR_DIAGNOSTICS_MISSING")


class OCRAdapter(InjectedRoleAdapter):
    logical_role = LogicalRole.LOCAL_OCR

    def __init__(self, runner: Runner) -> None:
        super().__init__(runner, validate_ocr_output)
