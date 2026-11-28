"""LocalEmbeddingSeam runs a local embedding model in the execution core's process isolation;
documents/processing/vector_generation.py checks compatibility manifests with it.

COMPATIBILITY (兼容): for an embedding model in a local Ollama (LocalEmbeddingSeam.execute, component
API). tests/modules/model_gateway/test_local_seam.py and
tests/modules/document_processing/test_vector_generation.py keep it.

Importing it discovers, starts and sends nothing.
"""

from memorive.models.gateway.local_embedding.seam import (
    LocalEmbeddingOutcome,
    LocalEmbeddingSeam,
    LocalSeamViolation,
    build_compatibility_manifest,
    validate_compatibility_manifest,
)

__all__ = [
    "LocalEmbeddingOutcome",
    "LocalEmbeddingSeam",
    "LocalSeamViolation",
    "build_compatibility_manifest",
    "validate_compatibility_manifest",
]
