"""The one re-copy of an anchor the model left without a quote, and why one still has none.

Every anchor of a content field or comparison quotes the shortest sentence of its passage that supports it. One
without gets one re-copy from that passage, whose copier may answer that no single sentence there supports it; it
is never pieced together from several sentences. An anchor still without a quote records why in quote_gap, which
the card review lists. The passages below are synthetic.
"""
from __future__ import annotations

import importlib

import pytest

from memorive.documents.card_distillation.card import CONTENT_FIELDS, LIST_FIELDS
from memorive.models.gateway.errors import GatewayError

distill = importlib.import_module("memorive.documents.card_distillation.distill")

COLD = "Reactors ran at 10 °C throughout the study."
PASSAGE = f"{COLD} Influent COD was kept below 500 mg/L."


def _copier(monkeypatch, reply):
    prompts = []
    monkeypatch.setattr(distill, "_reanchor_reply", lambda prompt, paper_id, path: prompts.append(prompt) or reply)
    monkeypatch.setattr(distill, "log", lambda *a, **k: None)
    return prompts


@pytest.mark.parametrize("reply, expected", [
    ({"quote": f" {COLD} "}, (COLD, None)),
    ({"quote": None}, (None, "several_passages")),
    ({"quote": "Reactors ran cold for a year."}, (None, "not_in_passage")),
    (None, (None, "copy_failed")),
])
def test_the_re_copy_gives_a_quote_or_says_why_not(monkeypatch, reply, expected):
    prompts = _copier(monkeypatch, reply)
    assert distill._fill_missing_quote("字段「boundary_conditions」中的以下各项:Cold", PASSAGE, "P1", "x") == expected
    # Its copier may answer that the passage has no single sentence for it, and must not piece one together.
    assert '{"quote": null}' in prompts[0] and "不要把几句拼成一句" in prompts[0]


def test_a_garbled_passage_is_named_as_the_reason(monkeypatch):
    _copier(monkeypatch, {"quote": "Reactors ran at 10 °C"})
    assert distill._fill_missing_quote("x", "Reactors ran at 1� °C.", "P1", "x") == (None, "garbled_source")


def test_a_failed_call_is_a_failed_copy(monkeypatch):
    def fail(prompt, max_tokens):
        raise GatewayError("no slot")
    monkeypatch.setattr(distill, "_call_distill", fail)
    monkeypatch.setattr(distill, "log", lambda *a, **k: None)
    assert distill._fill_missing_quote("x", PASSAGE, "P1", "x") == (None, "copy_failed")
    # The re-copy of a quote the model gave keeps its old prompt, which always asks for a quote.
    assert '{"quote": null}' not in distill._reanchor_prompt("x", PASSAGE)


def test_a_card_quotes_each_anchor_it_can_and_says_why_for_the_rest(monkeypatch):
    chunks = {"c1": PASSAGE, "c2": "The pilot plant treated 20 m3 per day."}
    records = [{"chunk_id": cid, "text": text, "section_path": "Results", "page_start": 2, "page_end": 2}
               for cid, text in chunks.items()]
    reply = {f: {"value": "Text", "anchors": [{"chunk_id": "c1", "quote": None}]} for f in CONTENT_FIELDS}
    for f in LIST_FIELDS:
        reply[f] = {"value": ["One item"], "anchors": [{"chunk_id": "c1", "quote": None}]}
    reply["key_results"] = {"value": "Cold and dilute.", "anchors": [{"chunk_id": "c1", "quote": None},
                                                                     {"chunk_id": "c2", "quote": "20 m3 per hour"}]}
    asked = []

    def copier(prompt, paper_id, path):
        asked.append(path)
        # A missing quote is re-copied with the prompt that allows null; a quote the passage lacks with the old one.
        return {"quote": COLD} if '{"quote": null}' in prompt else {"quote": "treated 20 m3 per hour"}
    monkeypatch.setattr(distill, "_reanchor_reply", copier)
    monkeypatch.setattr(distill, "log", lambda *a, **k: None)
    _fields, by_field = distill._validate_and_build(reply, records, chunks, "P1")
    assert by_field["key_results"] == [
        {"chunk_id": "c1", "quote": COLD, "section_page": "Results p.2"},
        {"chunk_id": "c2", "quote": None, "section_page": "Results p.2", "quote_gap": "not_in_passage"},
    ]
    assert all(by_field[f][0]["quote"] == COLD for f in CONTENT_FIELDS)
    assert asked.count("by_field.key_results[1].quote") == 1          # one re-copy each, no more
