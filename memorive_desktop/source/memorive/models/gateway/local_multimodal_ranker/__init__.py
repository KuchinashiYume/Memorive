"""A local multimodal model as a ranker: it returns the candidate ids in order, not scores.

COMPATIBILITY (兼容): for a multimodal model in a local Ollama. adapter.py sends the request to the local
address only, contracts.py holds the request and the checks of the reply. Used by
memorive/research/retrieval/candidate_retrieval.py when the rank mode is multimodal_listwise (off by
default); tests/modules/model_gateway/test_local_multimodal_ranker.py keeps it.
"""

from memorive.models.gateway.local_multimodal_ranker.adapter import LocalMultimodalRankerAdapter, LocalMultimodalRankerOutcome
from memorive.models.gateway.local_multimodal_ranker.contracts import (
    LocalMultimodalRankerViolation,
    build_request,
    render_document_for_listwise_rank,
    validate_binding,
    validate_rankings,
)

__all__ = [
    "LocalMultimodalRankerAdapter",
    "LocalMultimodalRankerOutcome",
    "LocalMultimodalRankerViolation",
    "build_request",
    "render_document_for_listwise_rank",
    "validate_binding",
    "validate_rankings",
]
