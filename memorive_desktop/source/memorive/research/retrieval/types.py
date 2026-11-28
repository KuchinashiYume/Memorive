"""The records retrieval passes along: QueryType, RetrievalStrategy and QueryUnderstanding (parameters
only), Candidate and CandidateSet (recall), ContextBlock and ContextPack (what the analysis gets;
job folders pickle the pack, and platform/pickle_compat.py reads old ones). limitation_interest is a
side signal beside the type, not a sixth type.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from memorive.research.retrieval.ownership import OwnershipContributor


class QueryType(str, Enum):
    """With no signal it is LOOKUP_CONCEPT with is_fallback set."""
    FIND_DATA = "find_data"                      # a number or measure
    FIND_METHOD = "find_method"                  # how something is done: a procedure, a technique
    FIND_COUNTEREXAMPLE = "find_counterexample"  # counter-evidence (sets counterexample_boost)
    REVIEW_SYNTHESIS = "review_synthesis"        # an overview: development, comparison
    LOOKUP_CONCEPT = "lookup_concept"            # what something is; also the fallback


@dataclass(frozen=True)
class RetrievalStrategy:
    """counterexample_boost is set only for FIND_COUNTEREXAMPLE: looking for stated limitations is not
    looking for counter-evidence. recall_emphasis is only a log hint.
    """
    qtype: QueryType
    counterexample_boost: bool = False
    limitation_interest: bool = False
    recall_emphasis: str | None = None           # 'key_data', 'method', 'diversity', 'counterexample', 'limitations' or None


@dataclass(frozen=True)
class QueryUnderstanding:
    question: str
    qtype: QueryType
    strategy: RetrievalStrategy
    matched_signals: tuple = ()                  # the signal words that matched, in order, once each; () for the fallback
    is_fallback: bool = False
    confidence: str = "rule"                     # 'rule' (a rule matched) or 'low' (fallback)


@dataclass(frozen=True)
class QueryFacet:
    """A question facet retrieved on its own."""
    id: str
    required: bool = True
    query_terms: tuple[str, ...] = ()
    preferred_card_paths: tuple[str, ...] = ()
    preferred_sections: tuple[str, ...] = ()
    preferred_block_types: tuple[str, ...] = ()
    min_evidence_blocks: int = 1


@dataclass(frozen=True)
class Candidate:
    """distance is Chroma's, smaller is closer, never a similarity. admission is always "active", which is
    not the same as reviewed. field is None when the card does not say. verified_by_evidence_review is
    None unless require_verified, and True only for an admission whose trigger is
    Trigger.EVIDENCE_REVIEW_VERDICT.value (the enum value, not a label).
    """
    chunk_id: str
    paper_id: str
    text: str
    distance: float
    admission: str = "active"
    field: str | None = None
    verified_by_evidence_review: bool | None = None
    credibility: str | None = None               # the card review's credibility of the field, passed on only
    rerank_score: float | None = None            # the reranker's score, used as the weight; None with reranking off
    ranking_rank: int | None = None              # the place in a model-generated ranking; not a score
    section_path: str | None = None               # DocumentChunk structure; missing stays unknown
    block_type: str | None = None
    page_start: int | None = None
    page_end: int | None = None
    metadata_status: str = "unknown"              # vector/chunk_sidecar/unknown; never inferred silently
    facet_ids: tuple[str, ...] = ()
    retrieval_reasons: tuple[str, ...] = ()
    source_role: str | None = None
    member_chunk_ids: tuple[str, ...] = ()
    logical_span_id: str | None = None
    logical_role: str | None = None
    # DATA-OWNERSHIP: one authoritative ownership fact and its immutable derived binding.
    ownership_subject_ref: str | None = None
    ownership_contract_version: str | None = None
    ownership_aggregation_policy: str | None = None
    data_ownership: str | None = None
    ownership_assertion_ref: str | None = None
    ownership_revision: int | None = None
    ownership_basis_ref: str | None = None
    ownership_projection_value: str | None = None
    ownership_projection_revision: int | None = None
    ownership_mix_state: str | None = None
    ownership_contributors: tuple[OwnershipContributor, ...] = ()
    ownership_escalated_by: tuple[str, ...] = ()
    ownership_digest: str | None = None
    ownership_resolution_status: str = "legacy_missing"
    ownership_error_codes: tuple[str, ...] = ()
    ownership_warnings: tuple[str, ...] = ()
    legacy_bucket: str = "L3_insufficient_authority"


@dataclass(frozen=True)
class CandidateSet:
    """No packing fields."""
    candidates: tuple                            # tuple[Candidate], by distance, within the per-paper limit, at most target
    target_active_count: int                     # the fixed number to recall (set by environment, not by library size)
    raw_recall_count: int                        # what Chroma returned (with overfetch)
    filtered_non_active_count: int               # dropped: not active, or not reviewed when required
    final_active_count: int
    reached_overfetch_cap: bool                  # MAX_OVERFETCH was reached with fewer than target
    require_verified: bool = False
    scope_mode: str = "shared"
    scope_paper_id: str | None = None


@dataclass(frozen=True)
class ContextBlock:
    """Packing fields only, nothing of the analysis or opportunities."""
    content: str
    source: dict                                 # where it comes from: {"chunk_id", "paper_id", "field"}; field may be None
    weight: float                                # the weight: 1/(1+max(distance, 0)) times the rules
    is_counterexample: bool                      # a likely counterexample (strong signals only; the analysis judges it)
    tokens: int                                  # ceil(len(content) x ratio) + overhead, an upper estimate
    admission: str = "active"
    verified_by_evidence_review: bool | None = None
    credibility: str | None = None
    rerank_score: float | None = None            # the Candidate's rerank_score, for records and diagnosis
    member_chunk_ids: tuple[str, ...] = ()
    logical_span_id: str | None = None
    logical_role: str | None = None
    facet_ids: tuple[str, ...] = ()
    retrieval_reasons: tuple[str, ...] = ()
    source_role: str | None = None
    metadata_status: str = "unknown"
    section_path: str | None = None
    block_type: str | None = None
    page_start: int | None = None
    page_end: int | None = None
    # DATA-OWNERSHIP: block binding is derived from Candidate/member contributors.
    block_ref: str | None = None
    ownership_subject_ref: str | None = None
    ownership_contract_version: str | None = None
    ownership_aggregation_policy: str | None = None
    data_ownership: str | None = None
    ownership_assertion_ref: str | None = None
    ownership_revision: int | None = None
    ownership_basis_ref: str | None = None
    ownership_mix_state: str | None = None
    ownership_contributors: tuple[OwnershipContributor, ...] = ()
    ownership_escalated_by: tuple[str, ...] = ()
    ownership_digest: str | None = None
    ownership_resolution_status: str = "legacy_missing"
    ownership_error_codes: tuple[str, ...] = ()
    ownership_warnings: tuple[str, ...] = ()
    legacy_bucket: str = "L3_insufficient_authority"


@dataclass(frozen=True)
class ContextPack:
    """The only literature context the analysis gets. estimated_tokens never exceeds token_hard_limit:
    whole blocks only, and an empty pack is allowed.
    """
    blocks: tuple
    estimated_tokens: int
    token_hard_limit: int
    counterexample_slots: dict                   # {"target": room for counterexamples, "filled": how many}; fewer are not padded
    truncated: bool                              # blocks were dropped for the token limit (details in the log)
    # ── candidate retrieval's counts, passed through unchanged ──
    raw_recall_count: int
    filtered_non_active_count: int
    final_active_count: int
    require_verified: bool = False
    scope_mode: str = "shared"
    scope_paper_id: str | None = None
    retrieval_mode: str = "multi_paper_synthesis"
    query_facets: tuple[QueryFacet, ...] = ()
    coverage_status: str = "not_assessed"
    missing_facets: tuple[str, ...] = ()
    coverage_by_facet: dict | None = None
    retry_count: int = 0
    fallback_used: bool = False
    answer_complete: bool | None = None
    bibliography_share: float = 0.0
    excluded_bibliography_count: int = 0
    # DATA-OWNERSHIP: only selected blocks contribute to this immutable pack snapshot.
    context_pack_ref: str | None = None
    context_pack_hash: str | None = None
    ownership_subject_ref: str | None = None
    ownership_contract_version: str | None = None
    ownership_aggregation_policy: str | None = None
    effective_data_ownership: str | None = None
    ownership_mix_state: str | None = None
    ownership_contributors: tuple[OwnershipContributor, ...] = ()
    ownership_escalated_by: tuple[str, ...] = ()
    ownership_digest: str | None = None
    ownership_resolution_status: str = "legacy_missing"
    ownership_error_codes: tuple[str, ...] = ()
    ownership_warnings: tuple[str, ...] = ()
    legacy_bucket: str = "L3_insufficient_authority"
    original_estimated_tokens: int = 0
    dropped_evidence_block_count: int = 0
    dropped_reason_counts: dict | None = None
    ownership_propagation_receipt: dict | None = None
    card_review_qualifications: tuple[dict, ...] = ()


@dataclass(frozen=True)
class LogicalSpan:
    """Runtime-only group; original member IDs remain the citation boundary."""
    logical_span_id: str
    member_chunk_ids: tuple[str, ...]
    content: str
    paper_id: str
    section_path: str | None
    logical_role: str
    block_type: str | None
    page_start: int | None
    page_end: int | None
    distance: float
    facet_ids: tuple[str, ...] = ()
    retrieval_reasons: tuple[str, ...] = ()
    source_role: str | None = None
    metadata_status: str = "unknown"
    field: str | None = None
    admission: str = "active"
    verified_by_evidence_review: bool | None = None
    credibility: str | None = None
    rerank_score: float | None = None
    # DATA-OWNERSHIP: aggregate every member; never inherit only members[0].
    ownership_subject_ref: str | None = None
    ownership_contract_version: str | None = None
    ownership_aggregation_policy: str | None = None
    data_ownership: str | None = None
    ownership_assertion_ref: str | None = None
    ownership_revision: int | None = None
    ownership_basis_ref: str | None = None
    ownership_mix_state: str | None = None
    ownership_contributors: tuple[OwnershipContributor, ...] = ()
    ownership_escalated_by: tuple[str, ...] = ()
    ownership_digest: str | None = None
    ownership_resolution_status: str = "legacy_missing"
    ownership_error_codes: tuple[str, ...] = ()
    ownership_warnings: tuple[str, ...] = ()
    legacy_bucket: str = "L3_insufficient_authority"
