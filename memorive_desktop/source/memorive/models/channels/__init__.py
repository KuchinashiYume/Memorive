"""Model channel attempts (one try of a call on one channel), their receipts and accounting:
evidence.py (record and checks, reading the execution core's handoff events), store.py (append-only,
one writer), accounting_projection.py, schemas/. Nothing in the app writes attempts yet.
"""
