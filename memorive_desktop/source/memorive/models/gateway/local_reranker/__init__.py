"""Local reranker models for retrieval calibration: requests, result checks and the doctor
(reranker_doctor, used by memorive/research/retrieval/retrieval_calibration/cli.py).

COMPATIBILITY (兼容): for a Qwen3 reranker model on this computer, run in its own Python environment.
Reached from the calibration command line and the tests (tests/modules/model_gateway/
test_local_reranker_*.py), not from the window.
"""

from memorive.models.gateway.local_reranker.adapter import LocalRerankerAdapter, LocalRerankerOutcome
from memorive.models.gateway.local_reranker.contracts import (
    LocalRerankerViolation,
    build_request,
    render_document_for_reranker,
    validate_compatibility_manifest,
)

__all__ = [
    "LocalRerankerAdapter",
    "LocalRerankerOutcome",
    "LocalRerankerViolation",
    "build_request",
    "render_document_for_reranker",
    "validate_compatibility_manifest",
]
