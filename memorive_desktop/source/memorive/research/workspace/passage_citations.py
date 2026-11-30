"""Attach a supplied continuation when a direct page lookup cites only the start of a split passage."""
from decimal import Decimal
import re
import unicodedata

from memorive.research.workspace.context_selection import requested_page_excerpts
from memorive.research.workspace.evidence import tokens


_REFERENCE = re.compile(r'\[(\d{1,4})\]')
_NUMBER = re.compile(r'(?<![\d.])[−+-]?\d+(?:\.\d+)?(?!\d)')
_GENERIC = frozenset('what which that this give from original physical page first second number value'
                     ' reported abstract paper table cite with decimal about approximately'.split())


def _numbers(text):
    text = unicodedata.normalize('NFKC', text)
    text = re.sub(r'(?<=\d),(?=\d{3}(?:\D|$))', '', text).replace('−', '-')
    return {Decimal(n) for n in _NUMBER.findall(text)}


def _continuation(left, right):
    """Return the two halves bordering a continuous prose paragraph, in their original wording."""
    if (left.get('line_end') or 0) + 1 != right.get('line_start'):
        return None
    before, after = left['text'], right['text']
    if not before or not after or not before[-1].isalpha() or not after[0].islower():
        return None
    return before.rsplit('\n\n', 1)[-1], after.split('\n\n', 1)[0]


def complete_page_reference(answer, citations, question, evidence):
    """Add a link only to the unique adjoining original passage containing the reported figure."""
    first = re.match(r'[^\n]+', answer)
    if not first or not citations or first[0].lstrip().startswith(('>', '\x60', '~')):
        return answer, citations, None
    marker, *extra = list(_REFERENCE.finditer(first[0])) or [None]
    if not marker or extra or not 1 <= int(marker[1]) <= len(citations):
        return answer, citations, None
    identity = citations[int(marker[1]) - 1]
    page = [r for r in requested_page_excerpts(evidence, question, ()) if r.get('material_layer') == 'original']
    current = next((r for r in page if r['id'] == identity), None)
    if current is None or len({(r['artifact_id'], r['page']) for r in page}) != 1:
        return answer, citations, None
    claimed = _numbers(first[0][:marker.start()]) - _numbers(current['text']) - {Decimal(current['page'])}
    if not claimed:
        return answer, citations, None
    terms = {w for w in tokens(question) if len(w) >= 4 and w not in _GENERIC}
    candidates = []
    for ref in page:
        if ref['id'] == identity:
            continue
        following = _continuation(current, ref)
        preceding = _continuation(ref, current) if not following else None
        if not (following or preceding):
            continue
        passage = following[1] if following else preceding[0]
        figures = claimed & _numbers(passage)
        if figures and len(terms.intersection(tokens(passage))) >= 2:
            candidates.append((ref['id'], figures))
    if len(candidates) != 1:
        return answer, citations, None
    companion, figures = candidates[0]
    ids = list(citations)
    if companion not in ids:
        ids.append(companion)
    answer = answer[:marker.end()] + '[' + str(ids.index(companion) + 1) + ']' + answer[marker.end():]
    return answer, ids, dict(cited=identity, continuation=companion, matched_values=sorted(str(n) for n in figures))
