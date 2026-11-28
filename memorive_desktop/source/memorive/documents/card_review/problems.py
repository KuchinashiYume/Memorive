"""A problem the card review finds, in one shape for the mechanical check, R1 to R9 and the judgments."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Problem:
    source: str                    # 'mechanical', 'transcription' (R1 to R9) or 'gpt'
    severity: str
    kind: str                      # 'broken_link' or 'malformed_anchor' for the mechanical check
    location: str                  # the exact place: by_field.key_results.chunk_ids[2], key_data[5].chunk_id
    detail: str
    field: str | None = None       # key_results / research_object / 'key_data' / None
    chunk_id: str | None = None    # the chunk_id concerned (None when empty or not a string)
    quote: str | None = None       # a short quote of a transcription problem (stored, not checked); None for the mechanical check


@dataclass
class MechanicalResult:
    ok: bool
    problems: list
    checked: int                   # chunk ids looked up (not counting malformed ones)
    resolved: int
    broken: int
    malformed: int
