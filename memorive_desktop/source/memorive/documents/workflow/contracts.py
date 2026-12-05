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


# The processing plan: how far a task goes. It is frozen with the task in workflow_definition.processing_plan;
# the definition's nodes are the steps this plan walks, in order.
#   base_card           01 (data review) 02 03 04 05 09: the card is admitted, a person reviews it, no analysis.
#   card_with_analysis  the nine (or ten) steps: context, analysis and judgment check before the human review.
#   analysis_for_card   06 07 08 09 on a card another task delivered (plan version 2, v2.10): a question the user
#                       asks of that card, in a task of its own (documents/workflow/card_analysis.py). Nothing
#                       before 06 runs again and the card's task keeps its files; its human review is of the analysis.
# The human review (09) is in every plan.
PLAN_VERSION = 1
BASE_CARD = 'base_card'
CARD_WITH_ANALYSIS = 'card_with_analysis'
ANALYSIS_FOR_CARD = 'analysis_for_card'
ANALYSIS_KINDS = (CARD_WITH_ANALYSIS, ANALYSIS_FOR_CARD)   # the plans that run an analysis
ADMISSION_NODE = '05_CARD_ADMISSION'
HUMAN_NODE = '09_HUMAN_FINAL'
BASE_CARD_NODE_IDS = (*Core_NODE_IDS[:5], HUMAN_NODE)
BASE_CARD_DATA_REVIEW_NODE_IDS = (*DATA_REVIEW_NODE_IDS[:6], HUMAN_NODE)
ANALYSIS_NODE_IDS = Core_NODE_IDS[5:8]
CARD_ANALYSIS_NODE_IDS = (*ANALYSIS_NODE_IDS, HUMAN_NODE)
TOPOLOGIES = {
    BASE_CARD: (BASE_CARD_NODE_IDS, BASE_CARD_DATA_REVIEW_NODE_IDS),
    CARD_WITH_ANALYSIS: (Core_NODE_IDS, DATA_REVIEW_NODE_IDS),
    ANALYSIS_FOR_CARD: (CARD_ANALYSIS_NODE_IDS,),
}
# The plan version that writes each kind. A version 1 program reads version 2 as unsupported and does not run it.
PLAN_VERSIONS = {BASE_CARD: PLAN_VERSION, CARD_WITH_ANALYSIS: PLAN_VERSION, ANALYSIS_FOR_CARD: 2}
# COMPATIBILITY (兼容): tasks of the development builds before v1.01 had eight steps (card 02, admission 04,
# context 05, analysis 06, human 08). No release ever ran them; they are read, shown and never resumed.
EARLY_DEVELOPMENT_NODE_IDS = (
    '01_DOCUMENT_INGEST', '02_CARD_DISTILL', '03_CARD_CROSS_CHECK', '04_CARD_ADMISSION',
    '05_CONTEXT_PACK', '06_ANALYSIS', '07_JUDGMENT_CROSS_CHECK', '08_HUMAN_FINAL',
)
# The files a delivered task of each plan has. core-source-document only when the original is kept in the
# library (not for a paper held in Zotero or Obsidian).
BASE_CARD_PRODUCTS = ('core-source-document', 'core-raw-document', 'core-clean-document', 'core-chunks',
                      'core-card', 'core-human-review', 'core-folder-manifest')
ANALYSIS_PRODUCTS = ('core-context-pack', 'core-analysis', 'core-judgment-review')
# An analysis asked of a delivered card: its material, the analysis (revised when 08 found disputes), the check and
# the human review of that analysis.
CARD_ANALYSIS_PRODUCTS = (*ANALYSIS_PRODUCTS, 'core-human-review')


def processing_plan(definition):
    """The plan of a frozen workflow definition: {version, kind, resumable}. A definition from before plans
    existed is read by its shape: the nine or ten steps are the full plan (version 0)."""
    ids = tuple(row['node_id'] for row in definition.get('nodes', []))
    plan = definition.get('processing_plan')
    if plan is None:
        if ids in TOPOLOGIES[CARD_WITH_ANALYSIS]:
            return {'version': 0, 'kind': CARD_WITH_ANALYSIS, 'resumable': True}
        if ids == EARLY_DEVELOPMENT_NODE_IDS:
            return {'version': 0, 'kind': CARD_WITH_ANALYSIS, 'resumable': False}
        raise ValueError('CORE_WORKFLOW_TOPOLOGY_UNSUPPORTED')
    # A plan written by a newer version could call models this one does not know to call: it is not guessed.
    if not isinstance(plan, Mapping) or plan.get('version') not in PLAN_VERSIONS.values():
        raise ValueError('CORE_PROCESSING_PLAN_VERSION_UNSUPPORTED')
    kind = plan.get('kind')
    # Version 2 brought one kind (an analysis asked of a card); any other kind with it comes from a newer program.
    if plan['version'] != PLAN_VERSION and PLAN_VERSIONS.get(kind) != plan['version']:
        raise ValueError('CORE_PROCESSING_PLAN_VERSION_UNSUPPORTED')
    if PLAN_VERSIONS.get(kind) != plan['version'] or ids not in TOPOLOGIES[kind]:
        raise ValueError('CORE_WORKFLOW_TOPOLOGY_UNSUPPORTED')
    return {'version': PLAN_VERSIONS[kind], 'kind': kind, 'resumable': True}


def node_ids_for(definition):
    """The steps a task runs, in order; a task this version cannot run raises."""
    if not processing_plan(definition)['resumable']:
        raise ValueError('CORE_WORKFLOW_TOPOLOGY_UNSUPPORTED')
    return tuple(row['node_id'] for row in definition['nodes'])


def plans_analysis(definition):
    """The task runs an analysis: the full plan, or an analysis asked of a delivered card. A caller that already
    has the plan (processing_plan) asks plan['kind'] in ANALYSIS_KINDS instead of reading the definition again."""
    return processing_plan(definition)['kind'] in ANALYSIS_KINDS


def makes_card(definition):
    """The task distills and delivers a card of its own (an analysis asked of a card uses another task's)."""
    return processing_plan(definition)['kind'] != ANALYSIS_FOR_CARD


def plan_definition(definition, kind):
    """A workflow definition (as build_core_execution_snapshot writes it, all nine or ten steps) cut to a plan."""
    if kind not in TOPOLOGIES:
        raise ValueError('CORE_PROCESSING_PLAN_KIND_INVALID')
    nodes = [dict(row) for row in definition['nodes']]
    if kind == BASE_CARD:
        nodes = [row for row in nodes if row['node_id'] not in ANALYSIS_NODE_IDS]
    elif kind == ANALYSIS_FOR_CARD:
        nodes = [row for row in nodes if row['node_id'] in CARD_ANALYSIS_NODE_IDS]
    planned = {**definition, 'schema_version': 'MemoriveCoreWorkflowDefinition-v3',
               'processing_plan': {'version': PLAN_VERSIONS[kind], 'kind': kind}, 'nodes': nodes}
    processing_plan(planned)
    return planned


def expected_products(definition, *, held_elsewhere=False):
    """The products a delivered task of this definition has. A task from before plans existed is held only to
    the card and the analysis, which every release delivered; its other files followed the layout of its time."""
    plan = processing_plan(definition)
    if plan['version'] == 0:
        return ('core-card', 'core-analysis')
    if plan['kind'] == ANALYSIS_FOR_CARD:
        return CARD_ANALYSIS_PRODUCTS
    products = BASE_CARD_PRODUCTS[1:] if held_elsewhere else BASE_CARD_PRODUCTS
    return products + ANALYSIS_PRODUCTS if plan['kind'] in ANALYSIS_KINDS else products


# What a person reads to review a task of each plan: the card, and the analysis when one was planned; for an
# analysis asked of a card, that analysis alone (the card has its own review).
REVIEW_ARTIFACTS = {
    BASE_CARD: ('core-card',),
    CARD_WITH_ANALYSIS: ('core-card', 'core-analysis'),
    ANALYSIS_FOR_CARD: ('core-analysis',),
}


def expected_review_artifacts(definition):
    """What a person reads to review a task of this definition (REVIEW_ARTIFACTS); tasks from before plans existed
    read as the full plan."""
    return REVIEW_ARTIFACTS[processing_plan(definition)['kind']]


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
    # A task of plan analysis_for_card: its frozen input (card_analysis.frozen_input), the card and chunks it reads
    # are copied below run_root/core_stages/card_analysis_input before it runs.
    card_analysis: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class CoreExecutionResult:
    artifacts: tuple[CoreArtifact, ...]
    metrics: Mapping[str, Any] = field(default_factory=dict)


__all__ = [
    "ANALYSIS_FOR_CARD",
    "ANALYSIS_KINDS",
    "BASE_CARD",
    "CARD_WITH_ANALYSIS",
    "Core_NODE_IDS",
    "REVIEW_ARTIFACTS",
    "expected_products",
    "expected_review_artifacts",
    "makes_card",
    "node_ids_for",
    "plan_definition",
    "plans_analysis",
    "processing_plan",
    "CoreArtifact",
    "CoreExecutionContext",
    "CoreExecutionResult",
]
