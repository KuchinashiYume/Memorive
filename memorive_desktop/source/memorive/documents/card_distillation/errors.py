"""Expected errors of card distillation, logged before they are raised; callers show the message.
Unexpected exceptions pass through.
"""
from __future__ import annotations


class EvidenceExtractionError(Exception):
    """Base of the expected errors."""


class SourceNotFoundError(EvidenceExtractionError):
    """[CleanMD] or [Chunks].jsonl not found. CleanMD alone is never distilled: it has no chunk_ids."""


class SourceInvalidError(EvidenceExtractionError):
    """Invalid CleanMD front matter, a chunk without chunk_id, or paper_id or ownership that differ."""


class OwnershipBlockedError(EvidenceExtractionError):
    """Entrusted, missing or unknown ownership is never sent to the cloud model."""


class ChunksTooLargeError(EvidenceExtractionError):
    """Input over the limit. Never cut: the model would call "not given" what it never read."""


class CardParseError(EvidenceExtractionError):
    """The reply is not valid JSON; it never becomes an empty card."""


class CardLanguageDriftError(CardParseError):
    """Core text has a long passage in another language that the source does not support."""


class CardFieldMissingError(EvidenceExtractionError):
    """A core field is missing or has the wrong shape."""


class CardAnchorInvalidError(EvidenceExtractionError):
    """A made-up chunk_id could not be repaired or removed without leaving a field with no anchor."""


class CardExistsError(EvidenceExtractionError):
    """[Card] exists and overwrite=True was not given."""


class KeyDataInvalidError(EvidenceExtractionError):
    """key_data failed its structure check; no half card is written. Meaning (a wrong value on a real
    anchor, a wrong scope) is left to the second-vendor review.
    """


class CardQuoteNotFoundError(EvidenceExtractionError):
    """A key_data quote from a clean source is still not a substring after one re-copy, the one clear sign
    of a made-up sentence; no card is written. Other quote failures never raise it
    (distill._resolve_quote). A substring check does not prove the value follows from the sentence;
    that is for the second-vendor review.
    """

    def __init__(self, message: str, *, path: str | None = None, chunk_id: str | None = None,
                 reason: str | None = None, locator: dict | None = None):
        super().__init__(message)
        self.path = path                 # for people: key_data[3].quote / by_field.key_results[1].quote
        self.chunk_id = chunk_id
        self.reason = reason
        self.locator = locator or {}     # structured: block / entry_index / entry_no / field / anchor_index ...
