"""Converting documents of other formats (Word, older Office files, images ...) into text with anchors:
probing the format, converting, comparing candidates and diagnosing.

The conversion itself (DocumentConversionFacade) is entered by the command line (cli.py) and
tests/modules/document_processing/test_document_conversion.py. The app converts a document with
document_convert_convert.py and the engines in memorive/documents/processing/engines; from this package
its convert, clean and chunk steps use the page markers (diagnostics.py) and the document structure
contract uses the error (models.py).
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
