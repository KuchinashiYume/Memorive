"""Model transport: providers, routing, prompts, caches, cost and local model components.

Used outside through gateway.py (documents, research, retrieval, workflow; it calls providers/ and
router.py), providers/anthropic.py and deepseek.py (desktop/settings), local_structured_chat.py,
prompts/, prompt_cache.py, research_prompt_cache.py, resource_limits.py, execution_core/ (codex_cli.py
also parses Codex output) and local_multimodal_ranker/ (retrieval).

Not reached from the app's code (tests call most; entries in DEVELOPING.md): local_capability/
(python -m ... shows status), local_embedding/, local_reranker/doctor.py, model_api_relay/,
model_configuration/, vision_qualification/, routing_advisory.py, reviewer_*.py,
accounting/adapters and the other execution_core adapters.
"""
from memorive.models.gateway.gateway import (
    CANONICAL_EMBED_MODEL, ModelGateway, call, canonical_embed_model, embed, healthcheck, ocr,
    region_preflight, rerank,
)
__all__ = [
    "call", "embed", "rerank", "ocr", "healthcheck", "region_preflight",
    "ModelGateway", "CANONICAL_EMBED_MODEL", "canonical_embed_model",
]
