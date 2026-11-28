"""The errors of the card review, in two kinds:
- errors that stop the check (an unreadable card, YAML that does not parse, a chunk store that cannot
  be read or belongs to another paper) are raised; callers catch them instead of showing a traceback;
- problems with single anchors (a broken link, an unclear form) are not raised but recorded in
  MechanicalResult.problems.
"""
from __future__ import annotations

from memorive.documents.card_states import DecisionError


class EvidenceReviewError(Exception):
    """The base of the card review's errors."""


class CardUnreadable(EvidenceReviewError):
    """The card file cannot be read (missing, an I/O error)."""


class CardParseError(EvidenceReviewError):
    """The card's front matter is missing, does not parse as YAML, or is not a mapping."""


class ChunkStoreError(EvidenceReviewError):
    """The chunk store cannot be found, read or parsed, or its paper_id differs from the card's."""


class BatchContractExhausted(DecisionError):
    """A stage of the whole card used up its one retry for technical output; the caller must not run
    the whole card again."""


class OwnershipFailClosed(EvidenceReviewError):
    """The data is not clearly the user's own and no local review model is ready: it is never sent to an
    overseas cloud model, not even by the manual path. Not a DecisionError, so no retry and no admission.
    research.analysis.OwnershipFailClosed is a different class with the same name; code that runs both
    must catch both.
    """
