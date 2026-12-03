"""The workflow's node ids and the records a node run takes and returns (CoreExecutionContext,
CoreArtifact, CoreExecutionResult).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping


Core_NODE_IDS = (
    "01_DOCUMENT_INGEST",
    "02_CHUNK_EMBEDDING",
    "03_CARD_DISTILL",
    "04_CARD_CROSS_CHECK",
    "05_CARD_ADMISSION",
    "06_CONTEXT_PACK",
    "07_ANALYSIS",
    "08_JUDGMENT_CROSS_CHECK",
    "09_HUMAN_FINAL",
)


# New tasks have their own topology; old durable nine-node prefixes keep their IDs.
DATA_NODE = 'E2_DATA_REVIEW'
LOGIC_NODE = 'E2_LOGIC_REVIEW'
DATA_REVIEW_NODE_IDS = (Core_NODE_IDS[0], DATA_NODE, *Core_NODE_IDS[1:])
CORE_WORKER_CAPACITY = 9

def bind_context_profile(context, embedding, *, source_only=False):
    """Bind 06 to the effective 02, leaving its own retry count and 07's capacity intact."""
    if source_only or embedding["enabled"] is False:
        for field in ("execution_profile", "profile_kind"):
            context.pop(field, None)
        context.update(model="原文切片", provider="Memorive", profile_ref=None,
                       profile_source_node_id=None, configuration_source="SOURCE_CHUNKS")
    else:
        for field in ("model", "profile_ref", "profile_kind", "provider", "execution_profile"):
            if field in embedding:
                context[field] = embedding[field]
        context.update(profile_source_node_id="02_CHUNK_EMBEDDING", configuration_source="INHERITED_NODE_PROFILE")
    context["retrieval_embedding_profile_source_node_id"] = context["profile_source_node_id"]


def node_ids_for(definition):
    ids = tuple(row['node_id'] for row in definition.get('nodes', []))
    if ids not in (Core_NODE_IDS, DATA_REVIEW_NODE_IDS):
        raise ValueError('CORE_WORKFLOW_TOPOLOGY_UNSUPPORTED')
    return ids


@dataclass(frozen=True)
class CoreArtifact:
    artifact_id: str
    kind: str
    path: Path
    sha256: str
    display_name: str = ""
    classification: str = "PUBLIC_SAFE"


@dataclass(frozen=True)
class CoreExecutionContext:
    job_id: str
    attempt_id: str
    item_id: str
    source_path: Path
    source_name: str
    source_sha256: str
    run_root: Path
    artifact_root: Path
    workflow_definition: Mapping[str, Any]
    workflow_config: Mapping[str, Any]
    # Where the paper's original stays when it is a PDF of Zotero or Obsidian (documents/storage/external.py):
    # the products then hold no copy of it.
    held_elsewhere: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class CoreExecutionResult:
    artifacts: tuple[CoreArtifact, ...]
    metrics: Mapping[str, Any] = field(default_factory=dict)


__all__ = [
    "Core_NODE_IDS",
    "CoreArtifact",
    "CoreExecutionContext",
    "CoreExecutionResult",
]
