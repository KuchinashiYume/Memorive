"""The errors of the field-vector tools (FieldVectorError and its subclasses); each carries a fixed
code and context that is safe to show.
"""

from __future__ import annotations

# The base error and ContractViolation live in platform/hashed_payloads.py; the ranking code and its
# callers import them from here too.
from memorive.platform.hashed_payloads import ContractViolation, FieldVectorError


class SourceEligibilityError(FieldVectorError):
    code = "BLOCKED_SOURCE_INELIGIBLE"


class SourceSnapshotDriftError(FieldVectorError):
    code = "SOURCE_SNAPSHOT_DRIFT"


class IdentityConflict(FieldVectorError):
    code = "FIELD_VECTOR_IDENTITY_CONFLICT"


class EmbeddingProfileError(FieldVectorError):
    """Raised when a profile could call a model or masquerade as production."""

    code = "BLOCKED_EMBEDDING_PROFILE"
