"""Shared helpers of the inbox: time, canonical JSON and hashes, field checks, item states and
the item id of a file.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import re
from typing import Any, Mapping

from memorive.platform.errors import ApplicationError


CONTRACT_REVISION = "INBOX-InboxImportContract-r1"
IMPORTABLE_EXTENSIONS = frozenset(
    {".pdf", ".docx", ".pptx", ".xlsx", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".txt", ".md", ".json"}
)
INTERNAL_STATES = frozenset(
    {"IMPORTING", "QUEUED", "PROCESSING", "ERROR", "HANDED_OFF", "TRASHED", "DEDUPLICATED"}
)
DISPLAY_STATES = {"QUEUED": "已排队", "PROCESSING": "处理中", "ERROR": "异常"}
IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")


class InboxError(RuntimeError):
    def __init__(self, code: str, *, retryable: bool = False):
        super().__init__(code)
        self.code = code
        self.retryable = retryable


class InboxItemUnavailable(InboxError, ApplicationError):
    """The service can tell a caller that one inbox item has gone away."""
    category = "validation"


class BatchPlanChanged(ApplicationError):
    """The person needs a new preview before this file can start."""
    code = "BATCH_PLAN_CHANGED"
    category = "validation"


class WorkflowNotReady(ApplicationError):
    """A file dispatched while a workflow step has no model. No intent is written, so it stays queued and
    starts once models are set; an intent frozen with this workflow would fail in the worker and be
    replayed by every later dispatch of its key. An ApplicationError, so the code reaches the window and
    the companions (Zotero, Obsidian).
    """
    code = "INBOX_WORKFLOW_NOT_READY"
    category = "validation"
    retryable = True


def start_key(item_id: str) -> str:
    """The dispatch key of an imported file's job, shared by the automatic run and anything else that starts
    a file just imported, so the job starts once.
    """
    return f"auto:{item_id}"


PROMOTED_FROM_KINDS = frozenset({"research_attachment"})


def checked_promoted_from(value: Any) -> dict[str, str] | None:
    """Where in Memorive a file given to the inbox was kept before (import_paths promoted_from): a file added to a
    research conversation and taken into the library (research/workspace/library_intake.py). The window sends it,
    so its form is checked here; the inbox adds the sha256 of the bytes it binds, and the paper's task keeps it in
    its resolved input.
    """
    if value is None:
        return None
    if (not isinstance(value, Mapping) or set(value) != {"kind", "attachment_id", "project"}
            or value["kind"] not in PROMOTED_FROM_KINDS
            or not all(isinstance(value[key], str) and 0 < len(value[key]) <= 200 for key in ("attachment_id", "project"))):
        raise InboxError("INBOX_PROMOTED_FROM_INVALID")
    return dict(value)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def canonical_sha256(value: Any) -> str:
    return hashlib.sha256(canonical_bytes(value)).hexdigest().upper()


def immutable(value: Any) -> Any:
    return deepcopy(value)


def require_identifier(value: Any, field: str) -> str:
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise InboxError(f"INBOX_{field.upper()}_INVALID")
    return value


def require_item_state(value: Any) -> str:
    if value not in INTERNAL_STATES:
        raise InboxError("INBOX_ITEM_STATE_INVALID")
    return str(value)


def item_id_for(request_id: str, item_index: int, source_name: str) -> str:
    digest = hashlib.sha256(f"{request_id}\0{item_index}\0{source_name}".encode("utf-8")).hexdigest()
    return f"inbox_{digest[:24]}"


def batch_id_for(request_id: str) -> str:
    digest = hashlib.sha256(f"batch\0{request_id}".encode("utf-8")).hexdigest()
    return f"batch_{digest[:24]}"


__all__ = [
    "CONTRACT_REVISION",
    "DISPLAY_STATES",
    "IMPORTABLE_EXTENSIONS",
    "INTERNAL_STATES",
    "InboxError",
    "WorkflowNotReady",
    "batch_id_for",
    "canonical_bytes",
    "canonical_sha256",
    "checked_promoted_from",
    "immutable",
    "item_id_for",
    "require_identifier",
    "utc_now",
]

# COMPATIBILITY (兼容): names this module exported before, kept for code that imports them here.
__all__ = [*__all__, 'require_item_state']
