"""The initial pass, comparison pass and citation checker must use the same RawMD body."""
import pytest

from memorive.documents.data_review.logic import global_segment, prompt, segments, validate_response


TEXT = ("---\nlocal_label: Synthetic shelf A\n---\nCounts were recorded in June.\n"
        + "\n".join(f"Observation {n}: the instrument was checked before recording the sample." for n in range(10)))
HEADER = "Synthetic shelf A"


def result(citation=None):
    items = [{"role": "METHOD", "citation": citation, "summary": "Counting period"}] if citation else []
    return {"completed": True, "scope_summary": "Segment", "limitations": [], "findings": [],
            "relation_inventory": {"complete": True, "limitations": [], "items": items}}


@pytest.mark.parametrize("packed_budget", [-1, 100000])
def test_the_global_neighbors_use_the_same_blank_header_lines(packed_budget):
    local = segments(TEXT, max_chars=300)
    assert len(local) > 1 and all(HEADER not in part["text"] for part in local)
    responses = [result({"line": 4, "quote": "Counts were recorded"} if p["start_line"] <= 4 <= p["end_line"] else None)
                 for p in local]
    packet = global_segment(TEXT, local, responses, max_chars=10000, packed_max_chars=packed_budget)
    assert ("source_packet" in packet) == (packed_budget > 0)
    actual = prompt(packet, source_sha256="example")
    assert "Counts were recorded in June." in actual and HEADER not in actual


def test_header_words_cannot_be_used_as_a_local_inventory_citation():
    first = segments(TEXT, max_chars=300)[0]
    assert first["context_start_line"] <= 2 <= first["end_line"] and HEADER not in first["text"]
    with pytest.raises(ValueError, match="^LOGIC_CITATION_NOT_IN_SUPPLIED_SOURCE$"):
        validate_response(result({"line": 2, "quote": HEADER}), text=TEXT, segment=first)


def test_an_ordinary_paper_can_still_quote_the_same_words():
    plain = TEXT.replace("---\n", "Notes\n", 1)
    first = segments(plain, max_chars=300)[0]
    assert HEADER in first["text"]
    answer = result({"line": 2, "quote": HEADER})
    assert validate_response(answer, text=plain, segment=first) == answer
