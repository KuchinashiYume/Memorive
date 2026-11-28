"""Converting documents of other formats (Word, older Office, images ...) into text with anchors.
DocumentConversionFacade is reached by cli.py and test_document_conversion.py only. The app converts
with document_convert_convert.py and engines/; from here it uses the page markers (diagnostics.py),
and the document structure contract uses the error (models.py).
"""
from memorive.documents.processing.document_conversion.facade import DocumentConversionFacade, compare_candidates, convert_document, diagnose_conversion
from memorive.documents.processing.document_conversion.models import (
    ConversionAmendment,
    ConversionCandidate,
    ConversionReceipt,
    ConversionResult,
    DocumentConversionError,
    ExecutionStatus,
    FormatVerdict,
    RecognitionStatus,
    SelectionDecision,
    SelectionStatus,
)
from memorive.documents.processing.document_conversion.registry import CANONICAL_FORMATS, probe_document

__all__ = [
    "CANONICAL_FORMATS",
    "ConversionAmendment",
    "ConversionCandidate",
    "ConversionReceipt",
    "ConversionResult",
    "DocumentConversionError",
    "DocumentConversionFacade",
    "ExecutionStatus",
    "FormatVerdict",
    "RecognitionStatus",
    "SelectionDecision",
    "SelectionStatus",
    "compare_candidates",
    "convert_document",
    "diagnose_conversion",
    "probe_document",
]
