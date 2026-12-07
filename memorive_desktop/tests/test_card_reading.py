"""A card as a person reads it (documents/card_distillation/reading.py): in the library's card view on the desktop
(library.card_view, documents/library/card_reading.py) and in the card text an Agent gets
(research/workspace/connected_notes.py), which must name the same card version and the same places.

The paper is made up. Its card is written by the card writer (card.py) and its passages have the shape of a real
paper's (He et al. 2016): a number quoted from a table that has one table caption above it and another below, so
which caption is its own cannot be told from the passages alone.
"""
from __future__ import annotations

import base64
import hashlib
import json

import pytest

from memorive.documents.card_distillation import card as card_writer
from memorive.documents.card_distillation.reading import card_view, cited_places, places
from memorive.documents.library import LibraryProductError
from memorive.research.workspace import connected_notes
from memorive.research.workspace.desktop_connections import job_results
from tests.test_library_listing import JOB, PAPER, Desk
from tests.test_paper_bibliography import library

P = "DOC_1"
EN, ZH = {"language": "en-US"}, {"language": "zh-CN"}


def chunk(n, page, section, kind, text):
    return {"paper_id": P, "chunk_id": f"{P}#{n}", "page_start": page, "page_end": page, "section_path": section,
            "block_type": kind, "text": text}


ROWS = [
    chunk("c0001", 1, "1. Introduction", "paragraph", "Is deeper better? We ask whether stacking more layers helps."),
    chunk("c0002", 6, "4. Experiments", "figure_caption", "Table 3. Error rates (%, 10-crop testing) on validation."),
    chunk("c0003", 6, "4. Experiments", "table", "| model | top-1 err. |\n|---|---|\n| Net-152 | 19.38 |"),
    chunk("c0004", 6, "4. Experiments", "figure_caption", "Table 4. Error rates (%) of single-model results."),
    chunk("c0005", 7, "5. Discussion", "paragraph", "Our model may overfit on small sets."),
]
QUOTED_ROW = "| Net-152 | 19.38 |"


def anchor(n, quote=None, section_page=None):
    return {"chunk_id": f"{P}#{n}", "quote": quote, "section_page": section_page}


def written(tmp_path, *, verified=False):
    """The bytes of a card written as distillation writes it."""
    fields = {"research_question": "Is deeper better?", "research_object": ["ImageNet"], "method": ["stacking layers"],
              "key_results": "Net-152 reaches 19.38% top-1 error.", "author_conclusion": "Depth helps.",
              "boundary_conditions": ["10-crop testing only."]}
    by_field = {"research_question": [anchor("c0001", "Is deeper better?")],
                "key_results": [anchor("c0003"), anchor("c0003", QUOTED_ROW)],
                "research_object": [anchor("c0099", section_page="Appendix p.9")],  # not among the passages
                "method": [anchor("c0001")], "author_conclusion": [anchor("c0005")],
                "boundary_conditions": [anchor("c0005")]}
    key_data = [
        {"value": "19.38", "unit": "%", "metric": "top-1 error",
         "sample": "sample/control: Net-152 single model | phase/time: validation set | subprocess: Not given | "
                   "comparator: earlier single models",
         "stat": "stat_type: single value | n: Not given | significance: Not given",
         "quote": QUOTED_ROW, "chunk_id": f"{P}#c0003", "needs_review": True},
        {"value": "3", "unit": "层", "metric": "深度", "sample": "样本/对照组：浅层网络 | 阶段·时段：未给 | 子过程：未给 | 对照：未给",
         "stat": "统计类型：单值 | n：未给 | 显著性：未给", "quote": "三层", "chunk_id": f"{P}#c0404", "needs_review": False},
    ]
    aux = {"comparison_context": [{"object": "Net-152 vs Net-34", "condition": "validation", "groups": ["Net-34", "Net-152"],
                                   "scale": "top-1 error (%)", "time": "Not given",
                                   "anchors": [anchor("c0003", QUOTED_ROW), anchor("c0001")],
                                   "credibility": "flagged", "credibility_note": "[R5] Table 4 is not 10-crop"}],
           "author_limitations_outlook": {"limitations": [{"quote": "Our model may overfit on small sets.", "chunk_id": f"{P}#c0005"}],
                                          "outlook": []},
           "terms": [], "citations": []}
    fm = card_writer.build_card(paper_id=P, title="Deep nets", data_ownership="self", fields=fields, by_field=by_field,
                                distill_model="model-x", distilled_at="2026-12-01T21:57+09:00", schema_version=6,
                                key_data=key_data, aux=aux)
    path = card_writer.write_card(tmp_path / "card.md", fm)
    if verified:
        card_writer.apply_field_credibility(
            path, {f: {"credibility": "verified", "note": None} for f in card_writer.CONTENT_FIELDS},
            [{"credibility": "verified", "note": None, "danger": None}, {"credibility": "flagged", "note": "no such row"}])
    return path.read_bytes()


def test_a_number_shows_what_was_measured_where_and_both_captions_next_to_its_table(tmp_path):
    view = card_view(written(tmp_path), places(ROWS, with_text=True))
    number = view["numbers"][0]
    assert (number["value"], number["unit"], number["metric"]) == ("19.38", "%", "top-1 error")
    # "Not given" parts are left out; the object and conditions keep the card's words.
    assert number["sample"] == {"group": "Net-152 single model", "phase_time": "validation set",
                                "comparator": "earlier single models"}
    assert number["stat"] == {"stat_type": "single value"}
    source = number["source"]
    assert (source["state"], source["page_start"], source["section"], source["kind"], source["quote"]) == (
        "exact", 6, "4. Experiments", "table", QUOTED_ROW)
    assert [(c["side"], c["text"][:7]) for c in source["captions"]] == [("before", "Table 3"), ("after", "Table 4")]
    assert view["passages"][f"{P}#c0003"] == ROWS[2]["text"]


def test_a_place_is_exact_a_candidate_or_not_located(tmp_path):
    view = card_view(written(tmp_path), places(ROWS))
    assert [(s["state"], s["chunk"]) for s in view["question"]["sources"]] == [("exact", "c0001")]
    # The table the findings quote is shown once, as quoted, not again as a passage they were drawn from.
    assert [(s["state"], s["chunk"]) for s in view["findings"]["sources"]] == [("exact", "c0003")]
    [shape] = [part for part in view["more"] if part["field"] == "research_object"]
    assert [(s["state"], s["label"]) for s in shape["sources"]] == [("candidate", "Appendix p.9")]
    method = [part for part in view["more"] if part["field"] == "method"][0]
    assert [(s["state"], s["page_start"]) for s in method["sources"]] == [("candidate", 1)]
    lost = view["numbers"][1]
    assert lost["source"]["state"] == "unlocated" and "page_start" not in lost["source"]
    assert (lost["sample"], lost["stat"]) == ({"group": "浅层网络"}, {"stat_type": "单值"})  # the labels of a Chinese card


def test_limitations_come_with_their_quote_and_conditions_with_their_places(tmp_path):
    view = card_view(written(tmp_path), places(ROWS))
    [limit] = view["limitations"]
    assert (limit["text"], limit["source"]["state"], limit["source"]["page_start"]) == (
        "Our model may overfit on small sets.", "exact", 7)
    assert view["conditions"]["items"] == ["10-crop testing only."]
    assert [(s["state"], s["chunk"]) for s in view["conditions"]["sources"]] == [("candidate", "c0005")]
    # A comparison: its parts as written, how the card review found it (it is not repaired) and its own places.
    [comparison] = view["comparisons"]
    assert {k: comparison[k] for k in ("object", "condition", "groups", "scale", "checked", "check_note")} == {
        "object": "Net-152 vs Net-34", "condition": "validation", "groups": ["Net-34", "Net-152"],
        "scale": "top-1 error (%)", "checked": "flagged", "check_note": "[R5] Table 4 is not 10-crop"}
    assert "time" not in comparison and "anchors" not in comparison
    assert [(s["state"], s["chunk"]) for s in comparison["sources"]] == [("exact", "c0003"), ("candidate", "c0001")]


def test_the_version_is_the_hash_of_the_card_file_and_the_checks_are_the_cards(tmp_path):
    card = written(tmp_path, verified=True)
    view = card_view(card, places(ROWS))
    assert view["version"]["sha256"] == hashlib.sha256(card).hexdigest().upper()
    assert (view["version"]["made_at"], view["version"]["model"]) == ("2026-12-01T21:57+09:00", "model-x")
    assert view["findings"]["checked"] == "verified"
    assert [n["checked"] for n in view["numbers"]] == ["verified", "flagged"]
    assert view["machine"]["review_status"] == "pending" and "field_credibility" in view["machine"]


def test_cards_of_earlier_shapes_are_read(tmp_path):
    v3 = ("---\ntitle: Old\nresearch_question: Why?\nkey_results: Because.\nsource_anchor:\n  paper_id: DOC_1\n"
          "  by_field:\n    key_results: {section_page: p.6, chunk_ids: ['DOC_1#c0003']}\nschema_version: 3\n---\n")
    view = card_view(v3.encode(), places(ROWS))
    assert [(s["state"], s["page_start"]) for s in view["findings"]["sources"]] == [("candidate", 6)]
    assert view["question"]["sources"] == [] and view["numbers"] == [] and view["limitations"] == []
    v1 = "---\nresearch_question: Why?\nsource_anchor: {paper_id: DOC_1, chunk_id: 'DOC_1#c0001', section_page: p.1}\n---\n"
    assert [s["chunk"] for s in card_view(v1.encode(), places(ROWS))["question"]["sources"]] == ["c0001"]


def test_a_file_that_is_no_card_is_not_read_as_one():
    assert card_view(b"# Notes\n") is None
    assert card_view(b"---\ntitle: Only a title\n---\n") is None
    assert card_view(b"---\n: [unclosed\n---\n") is None


def paper_desk(tmp_path, card):
    desk = Desk(tmp_path)
    desk.job["artifact_bindings"] = [b for b in desk.job["artifact_bindings"] if b["artifact_id"] != "core-card"]
    desk.add("core-card", "[Card] Paper.md", card)
    desk.add("core-chunks", "[Chunks] Paper.jsonl", "\n".join(json.dumps(r) for r in ROWS).encode())
    return desk


def paper_id(shelf):
    [row] = shelf.call("library.list_artifacts", {"view": "literature"})["rows"]
    return row["artifact_id"]


def test_the_desktop_and_an_agent_see_the_same_version_and_places(tmp_path):
    shelf = library(paper_desk(tmp_path, written(tmp_path)), tmp_path)
    receipt = shelf.call("library.card_view", {"artifact_id": paper_id(shelf)})
    assert (receipt["status"], receipt["pages"]) == ("PASS", True)
    view = receipt["view"]
    assert view["passages"][f"{P}#c0003"] == ROWS[2]["text"]

    [result] = [r for r in job_results(shelf, JOB) if r["kind"] == "CORE_CARD"]
    assert all("text" not in place for place in result["places"].values())  # an Agent's card text has no passages
    for language in (EN, ZH):
        text = connected_notes.readable(result["markdown"], language, result["places"], result["source_hash"])
        assert view["version"]["sha256"][:12] in text
        number = connected_notes.where(view["numbers"][0]["source"], language)
        assert number in text and number.startswith({"en-US": "p. 6 · 4. Experiments", "zh-CN": "第 6 页 · 4. Experiments"}[language["language"]])
        assert connected_notes.where(view["limitations"][0]["source"], language) in text
        assert "Table 3" in text and "Table 4" in text and QUOTED_ROW in text


def test_without_its_chunks_a_card_shows_with_the_places_it_wrote_itself(tmp_path):
    """The chunks file is gone after the library listed it: the desktop and an Agent still get the card."""
    desk = paper_desk(tmp_path, written(tmp_path))
    shelf = library(desk, tmp_path)
    paper = paper_id(shelf)
    (desk.folder / "[Chunks] Paper.jsonl").unlink()
    receipt = shelf.call("library.card_view", {"artifact_id": paper})
    assert receipt["status"] == "PASS" and receipt["view"]["chunks_known"] is False
    [shape] = [part for part in receipt["view"]["more"] if part["field"] == "research_object"]
    assert [(s["state"], s["label"]) for s in shape["sources"]] == [("candidate", "Appendix p.9")]
    [result] = [r for r in job_results(shelf, JOB) if r["kind"] == "CORE_CARD"]
    assert result["places"] == {}
    text = connected_notes.readable(result["markdown"], EN, result["places"], result["source_hash"])
    assert "Appendix p.9" in text and "- **19.38 %** top-1 error" in text and "not located yet" in text


def test_what_the_check_found_follows_the_check(tmp_path):
    """The review's words on a field or number it found wrong, or whose place it doubts, in the view and after the
    check in an Agent's card text; a part it found right says only that."""
    written(tmp_path)
    card_writer.apply_field_credibility(
        tmp_path / "card.md",
        {**{f: {"credibility": "verified", "note": None} for f in card_writer.CONTENT_FIELDS},
         "key_results": {"credibility": "anchor_uncertain", "note": "[ANCHOR] the row is in Table 4"}},
        [{"credibility": "flagged", "note": "[VALUE]  the table\nsays 19.83"}, {"credibility": "verified", "note": None}])
    view = card_view((tmp_path / "card.md").read_bytes(), places(ROWS))
    assert (view["findings"]["checked"], view["findings"]["check_note"]) == ("anchor_uncertain", "[ANCHOR] the row is in Table 4")
    assert view["numbers"][0]["checked"] == "flagged" and view["question"]["check_note"] is None
    for language, found, number, right in (
            (EN, "*place to be checked: [ANCHOR] the row is in Table 4*", "the check found a problem: [VALUE] the table says 19.83",
             "*checked*"),
            (ZH, "*位置待核：[ANCHOR] the row is in Table 4*", "核对发现问题：[VALUE] the table says 19.83", "*已核对*")):
        text = connected_notes.card_text(view, language)
        assert found in text and right in text
        # A comparison is followed by how it was checked and its places, as a field is.
        assert "- Net-152 vs Net-34 — validation — Net-34, Net-152 — top-1 error (%)\n  *" in text
        assert "[R5] Table 4 is not 10-crop*\n  " in text
        [line] = [line for line in text.splitlines() if number in line]
        assert line.startswith("  " + connected_notes.where(view["numbers"][0]["source"], language))


def test_the_page_of_a_paper_comes_from_its_checked_pdf(tmp_path):
    desk = paper_desk(tmp_path, written(tmp_path))
    shelf = library(desk, tmp_path)
    paper = paper_id(shelf)
    source = shelf.call("library.card_source", {"artifact_id": paper})
    assert base64.b64decode(source["data_base64"]) == PAPER
    (desk.folder / "[PDF] Paper.pdf").write_bytes(b"%PDF another")
    with pytest.raises(LibraryProductError, match="HASH_MISMATCH"):
        shelf.call("library.card_source", {"artifact_id": paper})


def test_a_paper_without_a_readable_card_says_so(tmp_path):
    shelf = library(Desk(tmp_path), tmp_path)  # its card file holds "# Card"
    assert shelf.call("library.card_view", {"artifact_id": paper_id(shelf)})["status"] == "CARD_UNREADABLE"
    desk = Desk(tmp_path / "other")
    desk.job["artifact_bindings"] = [b for b in desk.job["artifact_bindings"] if b["artifact_id"] != "core-card"]
    shelf = library(desk, tmp_path / "other")
    assert shelf.call("library.card_view", {"artifact_id": paper_id(shelf)})["status"] == "NO_CARD"


def test_an_agent_is_given_only_the_places_its_card_cites(tmp_path):
    kept = cited_places(written(tmp_path), ROWS)
    assert set(kept) == {f"{P}#c0001", f"{P}#c0003", f"{P}#c0005"}  # not the captions, nor the unknown c0099, c0404
