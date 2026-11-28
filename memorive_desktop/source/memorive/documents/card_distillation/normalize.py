"""Normalizes a quote and its chunk the same way before the quote is checked as a substring. Only PDF
layout noise goes; words, digits, case, word order and hyphens inside a line never change, so a
changed word or number still fails to match. The steps, in the order they run:
(1) Unicode NFKC (full width, ligatures, µ to μ, superscripts to plain digits).
(4) Curly quotes and primes to straight ones.
(7) Paired Markdown emphasis marks and the spaces they leave (not snake_case, 2*3 or x**2).
(3) A hyphen directly before a line break goes, joining the word.
(6) Real HTML tags to a space (not the < and > of comparisons).
(2) A run of whitespace to one space.
(5) Trim.
(1) comes first so that the others see plain characters; (3) and (6) come before (2), which turns
line breaks into spaces.
Two limits: case is not folded (the re-anchor step handles it). NFKC turns 10⁵ into 105 and d⁻¹ into
d-1, so a faithful superscript quote can fail against garbled text; such a field is dropped rather
than the card refused.
"""
from __future__ import annotations

import re
import unicodedata

# (4) curly quotes and OCR primes to straight ones; NFKC does not do this
_CURLY = str.maketrans({
    "‘": "'", "’": "'", "‛": "'", "′": "'",
    "“": '"', "”": '"', "„": '"', "‟": '"', "″": '"',
})
# (7) only paired marks: math, wildcards, lists, snake_case, dunders and unclosed marks are not layout
# noise
_MD_STAR_EMPH = re.compile(
    r"(?<![\w*])(\*{1,3})(?=\S)(.+?)(?<=\S)\1(?![\w*])")
_MD_UNDERSCORE_EMPH = re.compile(
    r"(?<![\w_])_(?!_)(?=\S)(.+?)(?<=\S)(?<!_)_(?![\w_])")
_SPACE_BEFORE_CLOSING_PUNCT = re.compile(r"\s+([,.;:%)\]\}])")
_SPACE_AFTER_OPEN_PUNCT = re.compile(r"([\(\[\{])\s+")
_SPACE_AFTER_PAREN_COMPARE = re.compile(r"(?<=[\(\[])([<>])\s+(?=\d)")
# (6) only real tags: "< 100", "<10" and "x>y" stay
_HTML_TAG = re.compile(r"</?[A-Za-z][A-Za-z0-9]*[^<>]*>")
# (3) a hyphen right before a line break; compounds and ranges keep theirs
_LINE_HYPHEN = re.compile(r"-\r?\n")
# (2) \s covers every Unicode space
_WS = re.compile(r"\s+")
# PDF spaces next to "·" go only in products of scientific units where one has an exponent, so a
# relation such as "A · B" stays.
_UNIT_EXPONENT_TEXT = r"(?:\^)?[−⁻-](?:[0-9⁰¹²³⁴⁵⁶⁷⁸⁹]+)"
_UNIT_ATOM_TEXT = rf"[A-Za-zμµ]+(?:{_UNIT_EXPONENT_TEXT})?"
_SCIENTIFIC_UNIT_PRODUCT = re.compile(
    rf"(?<![A-Za-zμµ]){_UNIT_ATOM_TEXT}(?:\s*·\s*{_UNIT_ATOM_TEXT})+(?![A-Za-zμµ])"
)
_SCIENTIFIC_UNIT_EXPONENT = re.compile(_UNIT_EXPONENT_TEXT)
# Percent and per-mille tokens; their spaces go only next to Chinese text. No list of papers, metrics
# or values.
_PERCENTAGE_EXPRESSION = re.compile(
    r"(?:[<>≥≤~约]\s*)?\d+(?:\.\d+)?"
    r"(?:\s*(?:±|~|～|–|—|→|-)\s*\d+(?:\.\d+)?)?"
    r"\s*(?:%|％|‰)"
)


def _is_cjk_character(char: str) -> bool:
    """CJK only; never used to remove spaces between English words, digits or punctuation."""
    if not char:
        return False
    codepoint = ord(char)
    return (
        0x3400 <= codepoint <= 0x4DBF
        or 0x4E00 <= codepoint <= 0x9FFF
        or 0xF900 <= codepoint <= 0xFAFF
        or 0x20000 <= codepoint <= 0x2FA1F
    )


def _is_non_cjk_unicode_letter_or_number(char: str) -> bool:
    """Unicode categories only, with no list of names or allowed characters."""
    return bool(char) and not _is_cjk_character(char) and char.isalnum()


def _is_cjk_unicode_token_boundary(left: str, right: str) -> bool:
    return (
        _is_cjk_character(left)
        and _is_non_cjk_unicode_letter_or_number(right)
    ) or (
        _is_non_cjk_unicode_letter_or_number(left)
        and _is_cjk_character(right)
    )


def _cjk_percentage_pdf_whitespace_offsets(text: str) -> set[int]:
    """Only where CJK text borders the token or it has a Chinese qualifier."""
    removable: set[int] = set()
    for match in _PERCENTAGE_EXPRESSION.finditer(text):
        left_space_start = match.start()
        while left_space_start > 0 and text[left_space_start - 1].isspace():
            left_space_start -= 1
        left = text[left_space_start - 1] if left_space_start > 0 else ""

        right_space_end = match.end()
        while right_space_end < len(text) and text[right_space_end].isspace():
            right_space_end += 1
        right = text[right_space_end] if right_space_end < len(text) else ""

        has_cjk_context = (
            _is_cjk_character(left)
            or _is_cjk_character(right)
            or any(_is_cjk_character(char) for char in match.group(0))
        )
        if not has_cjk_context:
            continue
        if _is_cjk_character(left):
            removable.update(range(left_space_start, match.start()))
        if _is_cjk_character(right):
            removable.update(range(match.end(), right_space_end))
        removable.update(
            offset
            for offset in range(match.start(), match.end())
            if text[offset].isspace()
        )
    return removable


def _normalize_cjk_pdf_whitespace(text: str) -> tuple[str, list[int]]:
    percentage_whitespace = _cjk_percentage_pdf_whitespace_offsets(text)
    normalized, offsets = [], []
    index = 0
    while index < len(text):
        if not text[index].isspace():
            normalized.append(text[index])
            offsets.append(index)
            index += 1
            continue
        run_end = index + 1
        while run_end < len(text) and text[run_end].isspace():
            run_end += 1
        left = text[index - 1] if index > 0 else ""
        right = text[run_end] if run_end < len(text) else ""
        is_cjk_word_space = _is_cjk_character(left) and _is_cjk_character(right)
        is_cjk_unicode_token_space = _is_cjk_unicode_token_boundary(left, right)
        is_cjk_percentage_space = all(
            offset in percentage_whitespace for offset in range(index, run_end)
        )
        if not (
            is_cjk_word_space
            or is_cjk_unicode_token_space
            or is_cjk_percentage_space
        ):
            for offset in range(index, run_end):
                normalized.append(text[offset])
                offsets.append(offset)
        index = run_end
    return "".join(normalized), offsets


def _scientific_unit_pdf_whitespace_offsets(text: str) -> set[int]:
    removable: set[int] = set()
    for match in _SCIENTIFIC_UNIT_PRODUCT.finditer(text):
        if _SCIENTIFIC_UNIT_EXPONENT.search(match.group(0)) is None:
            continue
        index = match.start()
        while index < match.end():
            if not text[index].isspace():
                index += 1
                continue
            run_end = index + 1
            while run_end < match.end() and text[run_end].isspace():
                run_end += 1
            left = text[index - 1] if index > match.start() else ""
            right = text[run_end] if run_end < match.end() else ""
            if left == "·" or right == "·":
                removable.update(range(index, run_end))
            index = run_end
    return removable


def _normalize_cjk_and_scientific_unit_pdf_whitespace(text: str) -> tuple[str, list[int]]:
    unit_whitespace = _scientific_unit_pdf_whitespace_offsets(text)
    percentage_whitespace = _cjk_percentage_pdf_whitespace_offsets(text)
    normalized, offsets = [], []
    index = 0
    while index < len(text):
        if not text[index].isspace():
            normalized.append(text[index])
            offsets.append(index)
            index += 1
            continue
        run_end = index + 1
        while run_end < len(text) and text[run_end].isspace():
            run_end += 1
        left = text[index - 1] if index > 0 else ""
        right = text[run_end] if run_end < len(text) else ""
        is_cjk_word_space = _is_cjk_character(left) and _is_cjk_character(right)
        is_cjk_unicode_token_space = _is_cjk_unicode_token_boundary(left, right)
        is_unit_dot_space = all(offset in unit_whitespace for offset in range(index, run_end))
        is_cjk_percentage_space = all(
            offset in percentage_whitespace for offset in range(index, run_end)
        )
        if not (
            is_cjk_word_space
            or is_cjk_unicode_token_space
            or is_unit_dot_space
            or is_cjk_percentage_space
        ):
            for offset in range(index, run_end):
                normalized.append(text[offset])
                offsets.append(offset)
        index = run_end
    return "".join(normalized), offsets


def recover_unique_cjk_pdf_quote(quote: str, chunk_text: str) -> str | None:
    """The source text of a match that is unique once those spaces are ignored."""
    normalized_quote, _ = _normalize_cjk_pdf_whitespace(quote)
    normalized_chunk, offsets = _normalize_cjk_pdf_whitespace(chunk_text)
    if (
        not normalized_quote
        or sum(not char.isspace() for char in normalized_quote) < 8
    ):
        return None
    match_start = normalized_chunk.find(normalized_quote)
    if match_start < 0 or normalized_chunk.find(normalized_quote, match_start + 1) >= 0:
        return None
    match_end = match_start + len(normalized_quote) - 1
    if match_end >= len(offsets):
        return None
    candidate = chunk_text[offsets[match_start]:offsets[match_end] + 1]
    candidate_normalized, _ = _normalize_cjk_pdf_whitespace(candidate)
    if candidate_normalized != normalized_quote or candidate not in chunk_text:
        return None
    return candidate


def recover_unique_scientific_unit_pdf_quote(quote: str, chunk_text: str) -> str | None:
    """Like recover_unique_cjk_pdf_quote, also ignoring spaces in scientific units."""
    normalizer = _normalize_cjk_and_scientific_unit_pdf_whitespace
    normalized_quote, _ = normalizer(quote)
    normalized_chunk, offsets = normalizer(chunk_text)
    if (
        not normalized_quote
        or sum(not char.isspace() for char in normalized_quote) < 8
    ):
        return None
    match_start = normalized_chunk.find(normalized_quote)
    if match_start < 0 or normalized_chunk.find(normalized_quote, match_start + 1) >= 0:
        return None
    match_end = match_start + len(normalized_quote) - 1
    if match_end >= len(offsets):
        return None
    candidate = chunk_text[offsets[match_start]:offsets[match_end] + 1]
    candidate_normalized, _ = normalizer(candidate)
    if candidate_normalized != normalized_quote or candidate not in chunk_text:
        return None
    return candidate


def normalize(s: str) -> str:
    if not isinstance(s, str):
        return ""
    s = unicodedata.normalize("NFKC", s)   # (1) NFKC, first
    s = s.translate(_CURLY)                # (4) straight quotes
    s = _MD_STAR_EMPH.sub(r"\2", s)       # (7) paired Markdown * / ** / *** emphasis
    s = _MD_UNDERSCORE_EMPH.sub(r"\1", s) # (7) paired Markdown _ emphasis
    s = _SPACE_BEFORE_CLOSING_PUNCT.sub(r"\1", s)  # (7) space before closing punctuation
    s = _SPACE_AFTER_OPEN_PUNCT.sub(r"\1", s)      # (7) space after an opening bracket
    s = _SPACE_AFTER_PAREN_COMPARE.sub(r"\1", s)   # (7) only inside brackets: > 3 to >3
    s = _LINE_HYPHEN.sub("", s)            # (3) line-end breaks, before (2)
    s = _HTML_TAG.sub(" ", s)              # (6) HTML tags to a space, before (2); real tags only, never math <>
    return _WS.sub(" ", s).strip()         # (2) whitespace runs to one ASCII space, (5) trim


def quote_in_text(quote: str, chunk_text: str) -> bool:
    """An empty quote is always False: the empty string is in every chunk."""
    nq = normalize(quote)
    return bool(nq) and nq in normalize(chunk_text)
