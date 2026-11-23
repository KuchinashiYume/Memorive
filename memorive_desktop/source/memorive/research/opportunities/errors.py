"""The errors of the research opportunity pipeline (core.py) and its submission.

memorive/documents/card_states/opportunity_submission.py raises CandidateRejected as well. The
opportunities the window finds (facts.py, finder.py, runs.py) do not use them.
"""


class OpportunityAnalysisError(ValueError):
    """Base class for deterministic contract rejections."""


class ContractRejected(OpportunityAnalysisError):
    """An object does not satisfy the frozen successor contract."""


class SourceRejected(OpportunityAnalysisError):
    """A source, trigger, policy, or bounded-pool input is ineligible."""


class EvidenceRejected(OpportunityAnalysisError):
    """Evidence cannot be replayed from frozen inputs."""


class CandidateRejected(OpportunityAnalysisError):
    """An OpportunityCandidate violates identity, linkage, or state rules."""
