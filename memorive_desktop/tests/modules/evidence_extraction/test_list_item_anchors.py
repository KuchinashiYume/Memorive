"""Each item of a list field keeps its own sources (card schema v7, card.py).

A new card's anchor of a list field names the items it supports. Distillation keeps those names, merges
the same quote named for two items into one anchor, and treats an anchor naming no item as standing for
the whole field, as every anchor of an older card does. Taking items out, repairing one, or putting segment
cards together renumbers the names. The card below is synthetic.
"""
from __future__ import annotations

import importlib

from memorive.documents.card_distillation.card import (CONTENT_FIELDS, LIST_FIELDS, add_item_anchors,
                                                       item_anchor_positions, merge_item_anchors, reindex_item_anchors)
from memorive.documents.workflow import segmented_distill as segments

distill = importlib.import_module("memorive.documents.card_distillation.distill")

CHUNKS = {
    "c1": "Reactors ran at 10 °C throughout the study.",
    "c2": "Influent COD was kept below 500 mg/L and formaldehyde was dosed in the last phase.",
    "c3": "The study is an overview of anaerobic treatment.",
    "c4": "Results are reported for the pilot plant only.",
}
RECORDS = [{"chunk_id": cid, "text": text, "section_path": "Results", "page_start": 2, "page_end": 2}
           for cid, text in CHUNKS.items()]
DILUTE = "Influent COD was kept below 500 mg/L"


def _reply(boundary_anchors):
    reply = {f: {"value": "Text", "anchors": [{"chunk_id": "c3", "quote": None}]} for f in CONTENT_FIELDS}
    for f in LIST_FIELDS:
        reply[f] = {"value": ["One item"], "anchors": [{"chunk_id": "c3", "quote": None}]}
    reply["boundary_conditions"] = {"value": ["Cold", "Dilute", "Formaldehyde"], "anchors": boundary_anchors}
    return reply


def test_distillation_keeps_the_items_each_anchor_names(monkeypatch):
    logged = []
    monkeypatch.setattr(distill, "log", lambda module, event, **kw: logged.append(event))
    # The re-copy of an anchor without a quote finds no single sentence for it.
    monkeypatch.setattr(distill, "_reanchor_reply", lambda prompt, paper_id, path: {"quote": None})
    fields, by_field = distill._validate_and_build(_reply([
        {"chunk_id": "c1", "quote": "10 °C", "items": [0]},
        {"chunk_id": "c2", "quote": DILUTE, "items": [1]},
        {"chunk_id": "c2", "quote": DILUTE, "items": [2, 1]},   # the same quote for a second item: one anchor
        {"chunk_id": "c4", "quote": None, "items": [7]},        # names only an item the list does not have
        {"chunk_id": "c3", "quote": None},
    ]), RECORDS, CHUNKS, "P1")
    page = "Results p.2"
    assert by_field["boundary_conditions"] == [
        {"chunk_id": "c1", "quote": "10 °C", "section_page": page, "items": [0]},
        {"chunk_id": "c2", "quote": DILUTE, "section_page": page, "items": [1, 2]},
        {"chunk_id": "c4", "quote": None, "section_page": page, "quote_gap": "several_passages"},
        {"chunk_id": "c3", "quote": None, "section_page": page, "quote_gap": "several_passages"},
    ]
    # The one item of a one-item list needs no naming.
    assert all(by_field[f][0]["items"] == [0] for f in ("research_object", "method"))
    assert "list_anchor_without_items" in logged
    anchors = by_field["boundary_conditions"]
    assert item_anchor_positions(anchors, 2) == ([1], True)


def test_an_item_without_its_own_anchor_reads_the_anchors_that_name_no_item():
    anchors = [{"chunk_id": "c1", "items": [0]}, {"chunk_id": "c3"}, {"chunk_id": "c4"}]
    assert item_anchor_positions(anchors, 0) == ([0], True)
    assert item_anchor_positions(anchors, 1) == ([1, 2], False)
    # An older card: every anchor stands for every item.
    assert item_anchor_positions([{"chunk_id": "c3"}], 4) == ([0], False)


def test_the_same_passage_named_for_one_item_and_for_none_is_kept_both_ways():
    # The copy that names no item stands for the items with no anchor of their own; the other is item 1's own.
    whole = {"chunk_id": "c2", "quote": DILUTE}
    first = {"chunk_id": "c1", "quote": None, "items": [0]}
    named = {"chunk_id": "c2", "quote": DILUTE, "items": [1]}
    merged = merge_item_anchors([whole, first, named, dict(whole)])
    assert merged == [whole, first, named]
    assert item_anchor_positions(merged, 1) == ([2], True) and item_anchor_positions(merged, 2) == ([0], False)
    # A repaired item's new anchor on the passage its field shares leaves that passage to the other items.
    assert add_item_anchors([whole, first], [dict(whole)], 1) == merged


def test_taking_items_out_renumbers_the_anchors_and_drops_those_left_with_none():
    anchors = [{"chunk_id": "c1", "items": [0]}, {"chunk_id": "c2", "items": [1, 2]}, {"chunk_id": "c3"}]
    assert reindex_item_anchors(anchors, [0, 2]) == [
        {"chunk_id": "c1", "items": [0]}, {"chunk_id": "c2", "items": [1]}, {"chunk_id": "c3"}]
    assert reindex_item_anchors(anchors, [2]) == [{"chunk_id": "c2", "items": [0]}, {"chunk_id": "c3"}]


def test_a_repaired_item_gets_new_anchors_of_its_own_and_an_older_field_stays_field_wide():
    anchors = [{"chunk_id": "c1", "quote": None, "items": [0]}, {"chunk_id": "c2", "quote": None, "items": [1, 2]}]
    new = [{"chunk_id": "c4", "quote": None}]
    assert add_item_anchors(anchors, new, 1, replace=True) == [
        {"chunk_id": "c1", "quote": None, "items": [0]}, {"chunk_id": "c2", "quote": None, "items": [2]},
        {"chunk_id": "c4", "quote": None, "items": [1]}]
    assert add_item_anchors(anchors, new, 0) == [*anchors, {"chunk_id": "c4", "quote": None, "items": [0]}]
    older = [{"chunk_id": "c1", "quote": None}]
    assert add_item_anchors(older, new + older, 0) == [{"chunk_id": "c1", "quote": None}, {"chunk_id": "c4", "quote": None}]
    assert add_item_anchors(older, new, 0, replace=True) == new


def test_segment_cards_put_together_name_items_by_their_place_in_the_merged_list():
    merged = ["Cold", "Dilute", "Formaldehyde"]
    second_segment = ["Dilute", "Formaldehyde"]
    assert segments._renumbered({"chunk_id": "c2", "items": [0, 1]}, second_segment, merged) == {
        "chunk_id": "c2", "items": [1, 2]}
    assert segments._renumbered({"chunk_id": "c2", "items": [5]}, second_segment, merged) is None
    assert segments._renumbered({"chunk_id": "c3"}, second_segment, merged) == {"chunk_id": "c3"}
    a = {"object": "ResNet", "groups": ["34", "152"], "anchors": [{"chunk_id": "c1", "quote": None}]}
    b = {"object": "ResNet", "groups": ["34", "152"], "anchors": [{"chunk_id": "c2", "quote": None}]}
    [together] = segments._merged_comparisons([a, b, a])
    assert together["anchors"] == [{"chunk_id": "c1", "quote": None}, {"chunk_id": "c2", "quote": None}]
