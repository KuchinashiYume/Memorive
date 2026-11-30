"""Recognize a provider's explicit refusal to transcribe a page."""
from __future__ import annotations

import re


_DECLINES_TRANSCRIPTION = re.compile(
    r"^(?:(?:i(?:'m| am) sorry|sorry)\s*[,!.:—-]?\s*(?:but\s+)?)?"
    r"(?:i (?:can't|cannot|couldn't)|i(?:'m| am) (?:unable|not able|not permitted) to|"
    r"i (?:have to|must) (?:decline|refuse) to)\s+"
    r"(?:(?:transcribe|reproduce|copy)\s+(?:(?:the|this|that|your|an?)\s+)?"
    r"(?:(?:entire|full|original|provided|attached)\s+)*(?:page|image|document|text|scan|article|passage)\b"
    r"|(?:provide|give|supply|share)\b"
    r"[^.!?\n]{0,125}\b(?:transcription|transcript|verbatim|full text|word.for.word))",
    re.IGNORECASE,
)


def declined_transcription(text: object) -> bool:
    if not isinstance(text, str):
        return False
    start = text.lstrip().replace("’", "'").replace("‘", "'")
    if _DECLINES_TRANSCRIPTION.match(start):
        return True
    return re.match(r"^(?:the|a|my) (?:content|copyright|safety) (?:filter|policy|restriction)s? "
                    r"(?:has |have )?(?:blocked|prevented|blocks|prevents) .{0,90}transcription\b",
                    start, re.IGNORECASE) is not None

def transcription_engine(response: dict) -> str:
    """Prefer provider identity, then the saved request binding, then the generic route."""
    receipt = response.get("execution_receipt") or {}
    return (response.get("model") or receipt.get("returned_model")
            or receipt.get("requested_model") or "model_gateway_ocr")
