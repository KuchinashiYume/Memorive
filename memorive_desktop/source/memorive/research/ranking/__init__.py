"""Ranking of research material. For research Q&A and the runtime, research_policy.py,
research_ranking.py, research_rule.py and research_interests.py rank excerpts by the user's weights,
rules and interests, after finding them by words (word_search.py) and vectors (piece_vectors.py,
processed_vectors.py or a model the user chose). derived_penalty.py serves knowledge_feedback.
python -m memorive.research.ranking builds field-vector indexes (cli, candidate_index, migration,
locator, field_vectors). Research Q&A reaches shadow_contracts.py through query_dimensions.py. Only
direct imports (tests) reach the other shadow ranking modules: aggregation, providers,
candidate_union, counterevidence, field_search, semantic_field_profiles, semantic_field_search,
semantic_shadow_contracts, source_snapshot, structural_candidate and
retrieval_calibration_block_role_calibration.
"""

from memorive.research.ranking.locator import (
    LocatorError,
    PathBoundaryError,
)
from memorive.research.ranking.migration import FAIL_POINTS

__all__ = [
    "FAIL_POINTS",
    "LocatorError",
    "PathBoundaryError",
]

# COMPATIBILITY (兼容): names this package offered before, kept for code that imports them here.
from memorive.research.ranking.candidate_index import CandidateIndexError
from memorive.research.ranking.candidate_index import build_candidate_index
from memorive.research.ranking.candidate_index import validate_active_index_baseline
from memorive.research.ranking.candidate_index import validate_candidate_index_identity
from memorive.research.ranking.candidate_index import validate_candidate_profile
from memorive.research.ranking.candidate_index import validate_source_snapshot
from memorive.research.ranking.locator import load_and_validate_locator
from memorive.research.ranking.locator import make_locator
from memorive.research.ranking.locator import validate_locator
from memorive.research.ranking.migration import MigrationFailure
from memorive.research.ranking.migration import migrate_candidate
__all__ = [*__all__, 'CandidateIndexError', 'MigrationFailure', 'build_candidate_index', 'validate_active_index_baseline', 'load_and_validate_locator', 'make_locator', 'migrate_candidate', 'validate_locator', 'validate_candidate_index_identity', 'validate_candidate_profile', 'validate_source_snapshot']
