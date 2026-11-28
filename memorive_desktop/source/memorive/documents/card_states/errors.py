"""The errors of the card state machine. Callers catch them and show the message; any other exception
is a likely bug and is raised, never swallowed.
"""
from __future__ import annotations


class KnowledgeAdmissionError(Exception):
    """An error of the card state machine."""


class AdmissionBlocked(KnowledgeAdmissionError):
    """An analysis admission request does not meet its conditions."""


class RealStateTransitionForbidden(KnowledgeAdmissionError):
    """The build-only analysis admission adapter was used for a real card state change."""


class IllegalTransitionError(KnowledgeAdmissionError):
    """A move that is never allowed, such as back from active, to archive, or to the same state."""


class TransitionNotEnabledError(KnowledgeAdmissionError):
    """A legal move the app does not make, such as active to quarantined (the artifact registry would
    start it).
    """


class TriggerNotAcceptedError(KnowledgeAdmissionError):
    """Not raised any more; kept for code that imports it."""


class MissingBasisError(KnowledgeAdmissionError):
    """A move without a reason or without a Trigger member."""


class CardStateError(KnowledgeAdmissionError):
    """The card file cannot carry its state (bad front matter or review_status line, or no paper_id);
    nothing is guessed and the file is not touched.
    """


class KnowledgeAdmissionLogAppendError(KnowledgeAdmissionError):
    """The admission log cannot be written: before the move (the card is not moved) or after it (raised,
    so the missing line shows).
    """


class DecisionError(KnowledgeAdmissionError):
    """The decision step failed and may be retried; this is not a FAIL verdict. Only this means a retry,
    so a real bug is never taken for a passing error.
    """


class DecisionContractError(KnowledgeAdmissionError):
    """decision_source returned something that is not a Verdict: a bug, never taken as PASS or FAIL."""
