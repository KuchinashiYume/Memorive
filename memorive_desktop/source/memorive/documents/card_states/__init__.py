"""Card review states (pending, active, quarantined) and the admission log: machine.py moves a card,
card_io.py reads and writes review_status, dispatch.py runs automatic review,
knowledge_admission_log.py logs each move. The workflow, retrieval, research recommendations and the
desktop service read review status. The submission, preview and analysis admission modules serve the
document registry, publication_preview.py or only tests; the app does not reach them.
"""
from memorive.documents.card_states.states import PENDING, ACTIVE, QUARANTINED, STATES, is_legal, is_core_enabled
from memorive.documents.card_states.card_io import read_status, read_data_id
from memorive.documents.card_states.machine import (
    transition,
    apply_verdict,
    Trigger,
    Verdict,
)
from memorive.documents.card_states.knowledge_admission_log import read_records
from memorive.documents.card_states.dispatch import auto_review, AutoResult, ReviewDecision
from memorive.documents.card_states.errors import (
    KnowledgeAdmissionError,
    IllegalTransitionError,
    TransitionNotEnabledError,
    TriggerNotAcceptedError,
    MissingBasisError,
    CardStateError,
    KnowledgeAdmissionLogAppendError,
    DecisionError,
    DecisionContractError,
)
__all__ = [
    "PENDING",
    "ACTIVE",
    "QUARANTINED",
    "STATES",
    "is_legal",
    "is_core_enabled",
    "read_status",
    "read_data_id",
    "transition",
    "apply_verdict",
    "auto_review",
    "AutoResult",
    "ReviewDecision",
    "Trigger",
    "Verdict",
    "read_records",
    "KnowledgeAdmissionError",
    "IllegalTransitionError",
    "TransitionNotEnabledError",
    "TriggerNotAcceptedError",
    "MissingBasisError",
    "CardStateError",
    "KnowledgeAdmissionLogAppendError",
    "DecisionError",
    "DecisionContractError",
]

# COMPATIBILITY (兼容): names this package offered before, kept for code that imports them here.
from memorive.documents.card_states.machine import manual_approve
from memorive.documents.card_states.machine import manual_reject
from memorive.documents.card_states.errors import AdmissionBlocked
from memorive.documents.card_states.errors import RealStateTransitionForbidden
__all__ = [*__all__, 'manual_approve', 'manual_reject', 'AdmissionBlocked', 'RealStateTransitionForbidden']
