"""Recognize a provider's explicit refusal to transcribe a page."""
from __future__ import annotations

import re


_PAGE_TEXT = (r"(?:(?:this|that|the|your|an?)\s+)?"
              r"(?:(?:entire|full|original|provided|supplied|attached|copyrighted)\s+)*"
              r"(?:page|image|document|text|scan|article|passage)\b")
_DECLINES_TRANSCRIPTION = re.compile(
    r"^(?:(?:i(?:'m| am) sorry|sorry)\s*[,!.:—-]?\s*(?:but\s+)?)?"
    r"(?:i (?:can't|cannot|couldn't)|i(?:'m| am) (?:unable|not able|not permitted) to|"
    r"i (?:have to|must) (?:decline|refuse) to)\s+"
    rf"(?:(?:transcribe|reproduce|copy)\s+{_PAGE_TEXT}|(?:provide|give|supply|share)\s+"
    r"(?:(?:a|the|you with|full|complete|exact|verbatim|word.for.word)\s+)*"
    r"(?:transcription|transcript|verbatim text|full text|verbatim copy))"
    rf"(?:\s+(?:of|from|in|on)\s+{_PAGE_TEXT})?"
    r"(?=\s*(?:[.!?,;:]|$)|\s+(?:verbatim|word.for.word|in full|because|due to|as requested)\b)",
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
