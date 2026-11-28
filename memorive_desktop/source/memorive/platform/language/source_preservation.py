"""Keeps Han text that a model or a template added out of artifacts whose source is not in Han script;
passages that really are in the source stay allowed.
"""
from __future__ import annotations

import re
from collections.abc import Iterable


_HAN_CHAR_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
_HAN_RUN_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+")
_ESCAPED_UNICODE_RUN_RE = re.compile(r"(?:\\u[0-9a-fA-F]{4})+")
_KANA_RE = re.compile(r"[\u3040-\u30ff]")
_SOURCE_HAN_MAIN_RATIO = 0.20
_LANGUAGE_ALIASES = {
    "zh": "zh",
    "zh-cn": "zh",
    "zh-hans": "zh",
    "chinese": "zh",
    "ja": "ja",
    "ja-jp": "ja",
    "japanese": "ja",
    "en": "en",
    "en-us": "en",
    "en-gb": "en",
    "english": "en",
}


class SourceLanguageDriftError(RuntimeError):
    """A user-facing artifact contains foreign Han text absent from its source."""


def normalize_source_language(value: str | None) -> str:
    folded = str(value or "").strip().casefold().replace("_", "-")
    return _LANGUAGE_ALIASES.get(folded, "mul" if folded == "mul" else "und")


def language_display_name(value: str | None) -> str:
    return {"zh": "Chinese", "ja": "Japanese", "en": "English"}.get(normalize_source_language(value), "the original source language (undetermined or mixed; preserve each passage, do not translate it)")


def _join_text(value: str | Iterable[object]) -> str:
    if isinstance(value, str):
        return value
    return "\n".join(str(item or "") for item in value)


def detect_source_language(value: str | Iterable[object]) -> str:
    """From source content only, never from a model reply or a file name."""

    from memorive.platform.language.source import describe
    return describe(_join_text(value))['language']


def validate_generated_language(
    *,
    source_text: str,
    generated_text: str,
    source_language: str,
    artifact_name: str,
) -> None:
    """For an English source, a run of Han characters is accepted only if that exact run is in the source."""

    language = normalize_source_language(source_language)
    if language != "en":
        return
    source = str(source_text or "")
    generated = str(generated_text or "")
    compact_source = re.sub(r"\s+", "", source)
    spans = [match.group(0) for match in _HAN_RUN_RE.finditer(generated)]
    for match in _ESCAPED_UNICODE_RUN_RE.finditer(generated):
        try:
            decoded = match.group(0).encode("ascii").decode("unicode_escape")
        except UnicodeError:
            continue
        spans.extend(item.group(0) for item in _HAN_RUN_RE.finditer(decoded))

    violations: list[str] = []
    for span in spans:
        if span in source or span in compact_source:
            continue
        if span not in violations:
            violations.append(span)
    if violations:
        preview = ", ".join(violations[:6])
        raise SourceLanguageDriftError(
            f"SOURCE_LANGUAGE_DRIFT:{artifact_name}:source=en:added_han={preview}"
        )
