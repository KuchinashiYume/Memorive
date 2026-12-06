"""How text is cut into words and pieces for the search of research Q&A, and how pieces are scored
(research/ranking/word_search.py)."""
from __future__ import annotations

import numpy as np
import pytest

from memorive.research.ranking import word_search
from memorive.research.ranking.word_search import PIECE, STEP, WordIndex, best_piece, fused, index_of, pieces, words


@pytest.mark.parametrize("text, expected", [
    ("a rise of 1.8 kPa and 0.4%", ["rise", "1.8", "kpa", "0.4%", "0.4"]),
    ("５．７１％ of 15‰, 3 mg/L", ["5.71%", "5.71", "15", "3", "mg"]),
    ("1,000 cells, 3 of 8", ["1000", "cell", "3", "8"]),
    ("mutant L192F of strain QR-7714, IL-6", ["mutant", "l192f", "strain", "qr-7714", "il-6"]),
    ("5.2-fold in 2.5 mL", ["5.2", "fold", "2.5", "ml"]),
    ("β-catenin and α", ["β", "catenin", "α"]),
    ("磷化钴电极", ["磷化", "化钴", "钴电", "电极"]),
    ("徹夜すると", ["徹夜", "夜す", "する", "ると"]),
    ("加Nb对晶粒的作用", ["加", "nb", "对晶", "晶粒", "粒的", "的作", "作用"]),
    ("naïve Müller", ["naiv", "muller"]),
    ("the of and x", []),
])
def test_numbers_codes_and_scripts_are_kept(text, expected):
    assert words(text) == expected


@pytest.mark.parametrize("first, second", [
    ("study", "studies"), ("increase", "increased"), ("increases", "increasing"), ("coating", "coated"),
    ("cut", "cutting"), ("class", "classes"), ("electrode", "electrodes"), ("varied", "varies"),
])
def test_forms_of_an_english_word_are_the_same_word(first, second):
    assert words(first) == words(second)


def test_different_words_stay_different():
    assert len({words(w)[0] for w in ("virus", "basis", "mass", "gas", "ring", "red", "bed")}) == 7


@pytest.mark.parametrize("length", [0, 1, PIECE, PIECE + 1, 1800, 1801])
def test_pieces_cover_the_text_and_overlap(length):
    spans = pieces("x" * length)
    assert spans[0][0] == 0 and spans[-1][1] == length
    assert all(b - a <= PIECE for a, b in spans)
    assert all(after[0] == before[0] + STEP and after[0] < before[1] for before, after in zip(spans, spans[1:]))


def test_a_word_counts_in_both_pieces_that_hold_it():
    text = "x " * 240 + "needle " + "y " * 400  # the needle stands at 480, in the part pieces 0 and 1 share
    index = WordIndex([("", text)])
    scored = np.flatnonzero(index.scores(words("needle")))
    assert list(scored) == [0, 1]


def test_the_title_counts_in_every_piece():
    index = WordIndex([("Biochar", "soil " * 400), ("Other", "soil " * 400)])
    score, _ = best_piece(index, index.scores(words("biochar")))
    assert score[0] > 0 and score[1] == 0
    assert (index.scores(words("biochar"))[index.excerpt_of == 0] > 0).all()


def test_the_excerpt_with_the_rarer_and_the_more_words_comes_first():
    texts = ["the electrode was prepared", "the electrode reached 87 mV", "the electrode was stored", "a battery"]
    index = WordIndex([("", t) for t in texts])
    score, _ = best_piece(index, index.scores(words("electrode 87 mV")))
    assert list(np.argsort(-score)[:1]) == [1] and score[0] > 0 and score[3] == 0


def test_rare_words_are_those_few_pieces_have():
    index = WordIndex([("", f"common text {n}") for n in range(400)] + [("", "common text with QR-7714")])
    assert index.rare(words("common QR-7714 absent")) == ["qr-7714"]


def test_an_index_of_nothing_scores_nothing():
    index = WordIndex([])
    assert len(index.scores(["a"])) == 0 and len(best_piece(index, index.scores(["a"]))[0]) == 0


def test_joining_by_rank_favours_what_both_rankings_like():
    by_words, by_vectors = np.asarray([9., 8., 0., 1.]), np.asarray([.2, .9, .8, .1])
    score = fused([by_words, by_vectors])
    assert list(np.argsort(-score)) == [1, 0, 3, 2]  # 3 is last in both, 2 is in one only
    assert fused([by_words])[0] == pytest.approx(1)  # first in all there is
    assert fused([by_words])[2] == 0  # not found by words: no rank


def test_an_excerpt_a_route_says_nothing_about_has_its_rank_by_another_one_there():
    by_words, by_vectors = np.asarray([9., 8., 7., 1.]), np.asarray([0., .9, .8, .7])
    assert list(np.argsort(-fused([by_words, by_vectors])))[0] == 1  # the first by words comes after, for want of a vector
    assert list(np.argsort(-fused([by_words, (by_vectors, by_words)])))[:2] == [0, 1]
    every = np.asarray([.6, .9, .8, .7])
    assert list(fused([by_words, (every, by_words)])) == list(fused([by_words, every]))


def test_the_index_of_the_same_excerpts_is_made_once():
    class Owner:
        pass

    owner, made = Owner(), []

    def excerpts():
        made.append(1)
        return [("", "text")]

    first = index_of(owner, "a", excerpts)
    assert index_of(owner, "a", excerpts) is first and len(made) == 1
    for key in "bcd":
        index_of(owner, key, excerpts)
    assert len(owner._word_indexes) == word_search.CACHED_SCOPES
