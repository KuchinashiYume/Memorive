"""Review orchestration: which completed analyses get reviewed, and those reviews as jobs.
trigger.py decides; operator.py creates, pauses, resumes, cancels and dispatches; event_store.py and
projection.py keep append-only events and compute state; recovery.py and qualification.py diagnose
crashes and judge offline runs. A component API entered through operator.py (DEVELOPING.md); the app
does not call it, tests do.
"""
from memorive.documents.card_review.review_orchestration.contracts import (
    ReviewOrchestrationContractError,
    build_analysis_review_receipt,
    build_review_job_spec,
    canonical_hash,
)
from memorive.documents.card_review.review_orchestration.event_store import AppendOnlyReviewEventStore
from memorive.documents.card_review.review_orchestration.operator import ReviewOrchestrationOperator
from memorive.documents.card_review.review_orchestration.qualification import qualify_offline_run
from memorive.documents.card_review.review_orchestration.recovery import diagnose_lock, diagnose_recovery
from memorive.documents.card_review.review_orchestration.trigger import TriggerRegistry, evaluate_trigger

__all__ = [
    "AppendOnlyReviewEventStore",
    "ReviewOrchestrationContractError",
    "ReviewOrchestrationOperator",
    "TriggerRegistry",
    "build_analysis_review_receipt",
    "build_review_job_spec",
    "canonical_hash",
    "diagnose_lock",
    "diagnose_recovery",
    "evaluate_trigger",
    "qualify_offline_run",
]
