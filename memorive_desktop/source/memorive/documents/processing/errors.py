"""The pipeline's errors, logged with step and error before they are raised; callers show the message."""
from __future__ import annotations


class DocumentProcessingError(Exception):
    """A pipeline error, such as a missing source, no data ownership or a paper_id clash."""


class EngineNotAvailable(DocumentProcessingError):
    """The engine is not registered or installed; nothing falls back quietly."""


class OcrSafetyValve(DocumentProcessingError):
    """OCR is needed but OCR through the gateway is not ready; there is no other fallback."""


class ScanSuspectError(DocumentProcessingError):
    """A digital PDF gave too little text, so it is probably a scan; no empty RawMD is written."""


class TextIntegrityError(DocumentProcessingError):
    """Badly damaged text (U+FFFD) is not passed on to later steps."""


# ── embedding's errors ──────────────────────────────────────────────────────────────
class OwnershipMissingError(DocumentProcessingError):
    """A chunk has no data_ownership; it is never sent to the cloud by default."""


class OwnershipRouteError(DocumentProcessingError):
    """data_ownership is not self or entrusted, or one paper's chunks differ."""


class EmbedLocalNotReadyError(DocumentProcessingError):
    """Entrusted data needs the local embedding model, which is not ready; never sent to the cloud instead."""


class VectorModelConflictError(DocumentProcessingError):
    """The collection holds another embedding_model or vector_type: a new model means re-embedding the
    library, so vectors are never mixed.
    """


class VectorDuplicateError(DocumentProcessingError):
    """A chunk_id is already stored (Chroma's add would ignore it silently)."""


class VectorWriteVerifyError(DocumentProcessingError):
    """What was read back after the write does not match the batch."""
