"""Which excerpts of a research answer's sources fit its context, and how much of each is shown
(research/workspace/context_selection.py).

Two made-up papers: A reports a yield increase on page 2 (and another on the same page), a result
that was not significant on page 3 and a later remark on page 5; B reports a recovery improvement.
The budget is a number of excerpts or of characters, as the caller's fits() decides.
"""
from __future__ import annotations

import re

import pytest

from memorive.research.workspace.context_selection import compose, part_of, select

QUESTION = "How much did the yield increase?"


def ref(identifier, document, page, line, text):
    return {"id": identifier, "artifact_id": document, "document_id": document, "page": page, "line_start": line,
            "text": text, "title": document}


A1 = ref("a1", "paper-a", 2, 1, "Results\nThe yield increased by 30% compared with controls.")
A3 = ref("a3", "paper-a", 2, 20, "Production increased by 12% in the second run.")
A2 = ref("a2", "paper-a", 3, 1, "The difference in yield was not statistically significant in the second reactor.")
A4 = ref("a4", "paper-a", 5, 1, "Production increased slightly in later runs.")
B1 = ref("b1", "paper-b", 4, 1, "Results\nRecovery improved by 18% relative to the untreated batch.")


def at_most(count):
    return lambda chosen: len(chosen) <= count


def ids(chosen):
    return [r["id"] for r in chosen]


def test_each_source_gets_one_excerpt_before_any_source_gets_a_second():
    assert sorted(ids(select([A1, A3, B1], QUESTION, at_most(2)))) == ["a1", "b1"]


def test_an_excerpt_too_long_for_the_budget_does_not_keep_its_source_out():
    long_a1 = dict(A1, text=A1["text"] + " " + "x" * 300)
    chosen = select([long_a1, A3, B1], QUESTION, lambda rows: sum(len(r["text"]) for r in rows) <= 160)
    assert sorted(ids(chosen)) == ["a3", "b1"]


def test_a_qualification_of_a_source_is_added_when_there_is_room():
    assert sorted(ids(select([A1, A2, B1], QUESTION, at_most(3)))) == ["a1", "a2", "b1"]


def test_without_room_a_qualification_replaces_its_own_source_head_while_another_source_keeps_a_finding():
    assert sorted(ids(select([A1, A2, B1], QUESTION, at_most(2)))) == ["a2", "b1"]


def test_a_methods_question_keeps_its_methods_passage_instead_of_a_qualification():
    methods = ref("a5", "paper-a", 1, 1, "Methods\nSamples were taken from batch reactors at 37 C.")
    assert sorted(ids(select([methods, A1, A2, B1], "What sampling method was used?", at_most(2)))) == ["a5", "b1"]


def test_a_single_source_never_trades_its_only_finding():
    assert ids(select([A1, A2], QUESTION, at_most(1))) == ["a1"]


def test_the_rest_comes_from_pages_not_yet_used_first():
    assert ids(select([A1, A3, A4], QUESTION, at_most(2))) == ["a1", "a4"]
    assert ids(select([A1, A3, A4], QUESTION, at_most(3))) == ["a1", "a4", "a3"]


# The parts of what a search found, and the pages of documents read in full

def found(identifier, text, *spans):
    return dict(ref(identifier, "paper-" + identifier, 1, 1, text), matched=[list(s) for s in spans])


def composed(found_rows, read, room, words=()):
    return {r["id"]: text for r, text in compose(found_rows, read, QUESTION, words, room, lambda r, text: len(text))}


SENTENCES = "First sentence here. The yield rose by 30 percent in May. Third sentence, unrelated. " + "Filler text follows. " * 30


def test_a_part_is_widened_to_the_sentences_it_stands_in():
    at = SENTENCES.index("rose by")
    assert part_of(found("f", SENTENCES, (at, at + 20))) == "… The yield rose by 30 percent in May. …"


def test_parts_that_meet_are_joined_and_distant_ones_are_marked():
    end = SENTENCES.rindex("Filler")
    text = part_of(found("f", SENTENCES, (0, 10), (12, 30), (end, end + 5)))
    assert text == "First sentence here. The yield rose by 30 percent in May. … Filler text follows."


def test_a_part_keeps_the_first_character_of_the_text():
    text = "15 kPa was held by the film of the sample " + "for an hour and then for another " * 40
    assert part_of(found("f", text, (450, 1050)))[:2] == "… "
    assert part_of(found("f", text, (90, 700))).startswith("15 kPa was held")


NO_ENDS = {
    "words": "rose by 99% to 1.11 ± 0.06 and 0.80 of 33.4 mL per 1,250 cells in L192F or QR-7714 at 10−4 mol " * 12,
    "Chinese": "膜通量达到33.4%而温度为35.5度样品共1250个其中0.80的部分在99%以上" * 30,
    "one long run": "ACGT0.80ACGT33.4" * 80,
}


@pytest.mark.parametrize("text", NO_ENDS.values(), ids=NO_ENDS)
def test_a_part_never_cuts_a_number_or_a_word_in_two(text):
    # No line or sentence ends within reach: the part begins and ends at a gap.
    number = re.compile(r"\d[\d.,]*\d%?|\d%?")
    whole = set(text.split()) if " " in text else set(number.findall(text))
    for start in range(130, 330):
        for end in (start + 260, start + 305):
            part = part_of(found("f", text, (start, end))).removeprefix("… ").removesuffix(" …")
            assert set(part.split() if " " in text else number.findall(part)) <= whole, (start, end)


def test_a_part_ends_with_its_sentence_or_line():
    text = "One. " + "a b c " * 60 + "x. The end is here. " + "d e f " * 60 + "\nNext line 12.5 kPa\n" + "g h i " * 60
    at = text.index("The end")
    assert part_of(found("f", text, (at + 4, at + 9))).startswith("… ") and "The end is here." in part_of(found("f", text, (at + 4, at + 9)))
    line = text.index("Next line")
    assert part_of(found("f", text, (line + 5, line + 9))) == "… Next line 12.5 kPa …"


def test_an_excerpt_found_nearly_whole_is_shown_whole():
    assert part_of(found("f", SENTENCES, (0, len(SENTENCES) - 40))) == SENTENCES
    assert part_of(ref("r", "d", 1, 1, "no part known")) == "no part known"


def test_the_first_are_shown_whole_and_the_others_by_their_parts():
    rows = [found(str(n), SENTENCES, (21, 57)) for n in range(7)]
    shown = composed(rows, [], 4 * len(SENTENCES) + 300)
    assert [text == SENTENCES for text in shown.values()] == [True] * 4 + [False] * 3
    assert all("rose by 30" in text and len(text) < 60 for text in list(shown.values())[4:])


def test_without_room_for_the_whole_the_first_are_shown_by_their_parts_too():
    rows = [found(str(n), SENTENCES, (21, 57)) for n in range(6)]
    shown = composed(rows, [], 300)
    assert len(shown) == 6 and all("rose by 30" in text and len(text) < 60 for text in shown.values())


def test_with_room_left_the_next_is_shown_whole_as_well():
    rows = [found(str(n), SENTENCES, (21, 57)) for n in range(6)]
    shown = composed(rows, [], 5 * len(SENTENCES) + 150)
    assert [text == SENTENCES for text in shown.values()] == [True] * 5 + [False]


def test_documents_read_in_full_get_half_of_the_room():
    rows = [found(str(n), SENTENCES[:300], (21, 57)) for n in range(40)]
    read = [ref(f"p{n}", "named", n, 1, f"Results page {n}. " + "A long page. " * 15) for n in range(10)]
    shown = composed(rows, read, 2000)
    of_found, of_read = [sum(len(t) for i, t in shown.items() if i.startswith("p") == named) for named in (False, True)]
    assert of_found >= 800 and of_read >= 600 and of_found + of_read <= 2000


def test_what_the_documents_do_not_need_goes_to_what_was_found():
    rows = [found(str(n), SENTENCES[:300], (21, 57)) for n in range(40)]
    shown = composed(rows, [ref("p", "named", 1, 1, "One short page.")], 2400)
    assert "p" in shown and len(shown) > 30


def test_one_too_long_does_not_keep_the_next_out():
    long = found("long", "x" * 500, (0, 500))
    assert set(composed([long, found("short", "fits", (0, 4))], [], 100)) == {"short"}


def test_the_words_of_the_search_help_choose_among_the_pages():
    pages = [ref(f"p{n}", "named", n, 1, "Results. " + word) for n, word in enumerate(["nothing", "overpotential", "other"])]
    assert list(composed([], pages, 24, words=["overpotential"])) == ["p1"]
