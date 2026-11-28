"""Card extraction: a model fills an evidence card's fields from a paper's CleanMD chunks. distill.py
runs one paper (segmented_distill/ a long one); normalize.py, anchor_repair.py and
core_language_recovery.py fix the reply before card.py writes the card. Called by the workflow, the
card review and research recommendations. The app does not reach the fact_identity_* modules; the
card review imports the contract core.
"""
from memorive.documents.card_distillation.distill import DistillResult, distill

__all__ = ["distill", "DistillResult"]
