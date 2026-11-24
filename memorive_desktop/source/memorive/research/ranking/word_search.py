"""Word search over short pieces of the excerpts. research_ranking.py calls it.

An excerpt holds up to 1800 characters, and the sentence that answers a question is often one line of it. So each
excerpt is cut into pieces of 600 characters that overlap by 150, with the document's title in front. A piece is what
is scored here (BM25) and what a vector is made of (piece_vectors.py); an excerpt counts as its best piece.

words() cuts text for this search only (evidence.tokens, which other parts compare excerpts by, stays as it is):
a number keeps its decimals and its per cent sign, a code such as L192F or QR-7714 stays whole, kana and Greek letters
count, Chinese and kana are taken in pairs, and an English word is cut to its stem.
"""
from __future__ import annotations

import collections
import math
import re
import unicodedata
from array import array
from functools import lru_cache

import numpy as np

PIECE, STEP = 600, 450
PIECE_VERSION = 'piece-600-450-v1'
CACHED_SCOPES = 2
_CJK = '぀-ヿ㐀-鿿'
_LETTER = r'[^\W\d_' + _CJK + ']'
_WORD = re.compile(r'[%s]+|%s+-?\d[^\W_%s]*|\d+(?:[.,]\d+)*%%?|%s+' % (_CJK, _LETTER, _CJK, _LETTER))
_STOP = frozenset('''a an and are as at be been between by can did do does for from had has have how if in into is it its
    more less not of on or our per than that the their these this those to was we were what when where which while who
    why will with within without'''.split())


def words(text):
    """The words of a text, in order, as this search compares them."""
    return [word for word, _ in _located(text)]


def _located(text):
    """(word, where it starts) for each word; the place is that of the text given, up to what NFKC changes in length."""
    out = []
    for match in _WORD.finditer(unicodedata.normalize('NFKC', text).lower()):
        raw, at = match.group(), match.start()
        if '぀' <= raw[0] <= 'ヿ' or '㐀' <= raw[0] <= '鿿':
            out += [(raw[i:i + 2], at + i) for i in range(max(1, len(raw) - 1))]
        elif raw[0].isdigit():
            out.append((re.sub(r',(?=\d{3}(?!\d))', '', raw), at))
        elif len(raw) == 1:
            if 'Ͱ' <= raw <= 'Ͽ':  # a Greek letter; a single Latin letter says nothing
                out.append((raw, at))
        elif raw not in _STOP:
            out.append((_stem(raw), at))
    return out


@lru_cache(maxsize=100_000)
def _stem(word):
    """The stem of an English word, by the plural, -ed and -ing rules of Porter's algorithm. Codes stay whole."""
    plain = ''.join(c for c in unicodedata.normalize('NFD', word) if not unicodedata.combining(c))
    if len(plain) <= 3 or not plain.isascii() or not plain.isalpha():
        return plain
    if plain.endswith('sses'):
        plain = plain[:-2]
    elif plain.endswith(('ies', 'ied')):
        plain = plain[:-3] + 'y'
    elif plain.endswith('s') and not plain.endswith(('ss', 'us', 'is')):
        plain = plain[:-1]
    for end in ('ed', 'ing'):
        stem = plain[:-len(end)]
        if plain.endswith(end) and len(stem) >= 3 and re.search('[aeiouy]', stem):
            if len(stem) > 3 and stem[-1] == stem[-2] and stem[-1] not in 'lsz':
                stem = stem[:-1]
            plain = stem
            break
    return plain[:-1] if plain.endswith('e') and len(plain) > 4 else plain


def pieces(text):
    """(start, end) of the pieces of an excerpt."""
    return [(at, min(at + PIECE, len(text))) for at in range(0, max(1, len(text) - PIECE + STEP), STEP)]


def piece_text(title, text, piece):
    return title + '\n' + text[piece[0]:piece[1]]


class WordIndex:
    """The words of the pieces of some excerpts; the same excerpts give the same index."""

    def __init__(self, excerpts):
        """excerpts: (title, text) of each excerpt."""
        vocabulary, term_of, piece_of = {}, array('i'), array('i')
        self.excerpt_of, self.piece = [], []
        titles = {}
        for number, (title, text) in enumerate(excerpts):
            first = len(self.piece)
            spans = pieces(text)
            self.piece += spans
            self.excerpt_of += [number] * len(spans)
            if title not in titles:
                titles[title] = [vocabulary.setdefault(w, len(vocabulary)) for w in words(title)]
            for n in range(len(spans)):
                term_of.extend(titles[title])
                piece_of.extend([first + n] * len(titles[title]))
            for word, at in _located(text):
                term = vocabulary.setdefault(word, len(vocabulary))
                n = min(at // STEP, len(spans) - 1)
                term_of.append(term)
                piece_of.append(first + n)
                if n and at < spans[n - 1][1]:  # the part two pieces share
                    term_of.append(term)
                    piece_of.append(first + n - 1)
        self.vocabulary = vocabulary
        self.excerpt_of = np.asarray(self.excerpt_of, dtype=np.int32)
        owner = np.frombuffer(piece_of, dtype=np.int32) if piece_of else np.zeros(0, np.int32)
        term = np.frombuffer(term_of, dtype=np.int32) if term_of else np.zeros(0, np.int32)
        self.length = np.bincount(owner, minlength=len(self.piece)).astype(np.float32)
        pair, count = np.unique(term.astype(np.int64) * max(1, len(self.piece)) + owner, return_counts=True)
        self._term, self._owner = np.divmod(pair, max(1, len(self.piece)))
        self._owner = self._owner.astype(np.int32)
        self._count = count.astype(np.float32)
        self._from = np.searchsorted(self._term, np.arange(len(vocabulary) + 1))

    def scores(self, wanted):
        """BM25 of every piece for the words wanted."""
        out, n = np.zeros(len(self.piece)), len(self.piece)
        mean = max(1.0, float(self.length.mean())) if n else 1.0
        for word in dict.fromkeys(wanted):
            term = self.vocabulary.get(word)
            if term is None:
                continue
            at = slice(self._from[term], self._from[term + 1])
            owner, found = self._owner[at], self._count[at]
            weight = math.log(1 + (n - len(owner) + .5) / (len(owner) + .5))
            out[owner] += weight * found * 2.2 / (found + 1.2 * (.4 + .6 * self.length[owner] / mean))
        return out

    def rare(self, wanted):
        """Those of the words that at most one piece in a hundred has: a number, a code, a name."""
        most = max(3, round(.01 * len(self.piece)))
        return [w for w in dict.fromkeys(wanted) if w in self.vocabulary and
                self._from[self.vocabulary[w] + 1] - self._from[self.vocabulary[w]] <= most]


def index_of(owner, key, excerpts):
    """The index of these excerpts, kept on owner for the next question about the same ones (key names them)."""
    kept = owner.__dict__.setdefault('_word_indexes', collections.OrderedDict())
    if key not in kept:
        kept[key] = WordIndex(excerpts())
        while len(kept) > CACHED_SCOPES:
            kept.popitem(last=False)
    kept.move_to_end(key)
    return kept[key]


def best_piece(index, piece_scores):
    """(score, piece number) of the best piece of each excerpt."""
    count = int(index.excerpt_of[-1]) + 1 if len(index.excerpt_of) else 0
    order = np.lexsort((-np.arange(len(piece_scores)), piece_scores))  # ties: the earlier piece
    best = np.zeros(count, np.int64)
    best[index.excerpt_of[order]] = order
    return (piece_scores[best] if count else np.zeros(0)), best


def fused(routes, k=60):
    """One score from several rankings of the same excerpts: by rank, 1 when an excerpt is first in all of them.
    routes: one array of scores per ranking. An excerpt a ranking gives 0 has no rank in it; where the route is a pair
    (scores, others), its rank by the others counts there instead."""
    def by_rank(scores):
        order = np.argsort(-scores, kind='stable')
        rank = np.empty(len(scores))
        rank[order] = np.arange(1, len(scores) + 1)
        return np.where(scores > 0, 1 / (k + rank), 0)
    parts = []
    for route in routes:
        scores, others = route if isinstance(route, tuple) else (route, None)
        part = by_rank(scores)
        parts.append(part if others is None else np.where(scores > 0, part, by_rank(others)))
    return sum(parts) * (k + 1) / len(parts) if parts else np.zeros(0)
