"""Link an exact source quotation to the supplied continuation where it appears."""
from decimal import Decimal
import re
import unicodedata

from memorive.research.workspace.context_selection import requested_page_excerpts


_REFERENCE = re.compile(r'\[(\d{1,4})\]')
_QUOTE = re.compile(r'"([^"\n]+)"|“([^”\n]+)”|「([^」\n]+)」|‘([^’\n]+)’')
_NUMBER = re.compile(r'(?<![\d.])[−+-]?\d+(?:\.\d+)?(?!\d)')


def _numbers(text):
    text = unicodedata.normalize('NFKC', text)
    text = re.sub(r'(?<=\d),(?=\d{3}(?:\D|$))', '', text).replace('−', '-')
    return {Decimal(n) for n in _NUMBER.findall(text)}


def _continuation(left, right):
    if (left.get('line_end') or 0) + 1 != right.get('line_start'):
        return None
    before, after = left['text'], right['text']
    if not before or not after or not before[-1].isalpha() or not after[0].islower():
        return None
    return before.rsplit('\n\n', 1)[-1], after.split('\n\n', 1)[0]


def _source_quotes(answer):
    """Positions are in the original answer, outside fenced or block-quoted material."""
    fence = ""
    start = 0
    for line in answer.splitlines(keepends=True):
        marker = re.match(r"^ {0,3}(\x60{3,}|~{3,})", line)
        if marker:
            if not fence:
                fence = marker[1]
            elif marker[1].startswith(fence):
                fence = ""
        elif not fence and not line.lstrip().startswith(">"):
            for quote in _QUOTE.finditer(line):
                phrase = ' '.join(quote[quote.lastindex].split())
                if _NUMBER.search(phrase) and any(ch.isalpha() for ch in phrase):
                    yield start + quote.end(), phrase
        start += len(line)


def complete_page_reference(answer, citations, question, evidence):
    """Attach evidence to the source's quoted words. A matching number alone cannot support a claim."""
    quotes = list(_source_quotes(answer)) if citations else []
    if not quotes:
        return answer, citations, None
    page = [r for r in requested_page_excerpts(evidence, question, ()) if r.get('material_layer') == 'original']
    if len({(r['artifact_id'], r['page']) for r in page}) != 1:
        return answer, citations, None
    used = {citations[int(m[1]) - 1] for m in _REFERENCE.finditer(answer) if 1 <= int(m[1]) <= len(citations)}
    borders = []
    for current in page:
        if current['id'] not in used:
            continue
        for ref in page:
            if ref['id'] in citations:
                continue
            following = _continuation(current, ref)
            preceding = _continuation(ref, current) if not following else None
            if following or preceding:
                passage = following[1] if following else preceding[0]
                borders.append((current['id'], ref['id'], ' '.join(passage.split())))
    for at, phrase in quotes:
        # A quote that is already present in the cited source needs no companion.
        if any(phrase in ' '.join(r['text'].split()) for r in page if r['id'] in used):
            continue
        matches = [(source, ref) for source, ref, passage in borders if phrase in passage]
        if len(matches) == 1:
            source, companion = matches[0]
            ids = [*citations, companion]
            marker = '[' + str(len(ids)) + ']'
            return (answer[:at] + marker + answer[at:], ids,
                    dict(cited=source, continuation=companion, matched_values=sorted(str(n) for n in _numbers(phrase))))
    return answer, citations, None
