"""Vectors of research pieces from step 02's chunk vectors (documents/processing/chunk_vectors.py);
piece_vectors.py stores them. Pieces are cut differently from chunks (and also from the PDF), so a
piece gets the mean of the chunks it contains, weighted by shared text; three words in a row count as
the same place. A wrong match costs rank, never truth, since the excerpt itself is shown. On test
papers this found as much as embedding the pieces, and more than the single nearest chunk, which
favours short chunks.
"""
from __future__ import annotations

import collections

from memorive.research.ranking.word_search import words

PROCESSING = 'processing'  # the research weights setting embedding_profile_ref: use what step 02 made
SHARED = .3  # so much of the shorter of the two must be the same


def _runs(text):
    said = words(text)
    return set(zip(said, said[1:], said[2:])) or set(zip(said))


def averaged(plain_texts, chunk_texts, vectors):
    """(a vector of length 1 for each text, whether any chunk stands in it), from the chunks of the same paper."""
    import numpy as np
    chunks = [_runs(text) for text in chunk_texts]
    stands = collections.defaultdict(list)
    for n, runs in enumerate(chunks):
        for run in runs:
            stands[run].append(n)
    rows, found = np.zeros((len(plain_texts), vectors.shape[1]), np.float32), []
    for k, text in enumerate(plain_texts):
        mine = _runs(text)
        shared = collections.Counter(n for run in mine for n in stands.get(run, ()))
        of = [(n, count) for n, count in shared.items()
              if count >= SHARED * min(len(chunks[n]), len(mine)) and count >= min(3, len(chunks[n]))]
        found.append(bool(of))
        if of:
            n, weight = zip(*of)
            rows[k] = np.average(vectors[list(n)].astype(np.float32), axis=0, weights=weight)
    return rows / np.maximum(np.linalg.norm(rows, axis=1, keepdims=True), 1e-12), found
