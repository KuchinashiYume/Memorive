"""The card-review batch prompt carries the card items it asks the model to check.

Since v1.01 the function that writes the batch input into the prompt was split in two and
returned None, so the prompt said ``null`` where the card items belong (fixed in 142a4d2).
The card below is synthetic.
"""
from __future__ import annotations

import json

import pytest

from memorive.documents.card_states import DecisionError
from memorive.documents.card_review import transcription as tx

Subject = tx._Subject
CHUNKS = {
    "c1": "We recruited 48 adult participants (24 women) from the university community.",
    "c2": "Samples were annealed at 450 °C for 2 h under argon.",
    "c3": "Mean reaction time decreased by 12% after training (p = 0.03).",
}
SUBJECTS = [
    Subject("by_field.sample", "sample", "- 共招募 84 名成年参与者，其中 24 名女性", ["c1"]),
    Subject("by_field.method", "method", "- 样品在氩气中于 540 °C 退火 2 小时", ["c2"]),
    Subject("by_field.result", "result", "- 训练后平均反应时间下降 12%（p = 0.03）", ["c3"]),
]


def _batch_input_block(prompt: str) -> dict:
    """The JSON object that follows the batch-input heading of the prompt."""
    decoder = json.JSONDecoder()
    for start in (index for index, char in enumerate(prompt) if char == "{"):
        try:
            value, _ = decoder.raw_decode(prompt[start:])
        except ValueError:
            continue
        if isinstance(value, dict) and "subjects" in value:
            return value
    raise AssertionError("no batch input object in the prompt")


def test_the_prompt_carries_every_card_item_and_its_sources():
    batch_input = tx._build_batch_input(SUBJECTS, CHUNKS)
    prompt = tx._build_batch_initial_prompt(batch_input)
    block = _batch_input_block(prompt)
    assert [row["location"] for row in block["subjects"]] == [s.location for s in SUBJECTS]
    assert [row["card_items"][0]["text"] for row in block["subjects"]] == [
        "共招募 84 名成年参与者，其中 24 名女性",
        "样品在氩气中于 540 °C 退火 2 小时",
        "训练后平均反应时间下降 12%（p = 0.03）",
    ]
    assert [row["chunk_ids"] for row in block["subjects"]] == [["c1"], ["c2"], ["c3"]]
    for text in CHUNKS.values():
        assert text in prompt


def test_a_subject_using_part_of_the_sources_keeps_its_own_scope():
    long_ids = {f"chunk-{'x' * 60}-{n}": f"source text {n}" for n in range(6)}
    everything = Subject("by_field.summary", "summary", "- 总结", list(long_ids))
    narrow = Subject("by_field.limit", "limit", "- 局限", [next(iter(long_ids))])
    batch_input = tx._build_batch_input([everything, narrow], long_ids)
    wired = tx._wire_batch_input(batch_input, batch_input["sources"])
    rows = {row["location"]: row for row in wired["subjects"]}
    # Whichever form is shorter may be sent, but the narrower subject never widens.
    assert rows["by_field.limit"]["chunk_ids"] == [next(iter(long_ids))]
    assert "source_scope_ref" not in rows["by_field.limit"]
    summary = rows["by_field.summary"]
    assert summary.get("chunk_ids") == list(long_ids) or summary.get("source_scope_ref") == "ALL_SOURCE_CONTEXT"


# A v7 card names which anchors support which item of a list field (card.py). Two conditions: one holds for the COCO
# experiment, the other for ImageNet.
ITEM_CHUNKS = {
    "imagenet": "All error rates are measured with 10-crop testing on the validation set unless stated otherwise.",
    "coco": "The detection implementation is the same for both networks.",
}
CARD = {
    "boundary_conditions": ["Error rates use 10-crop testing on ImageNet validation.",
                            "The COCO gain uses the same detection implementation for both networks."],
    "source_anchor": {"by_field": {"boundary_conditions": [
        {"chunk_id": "imagenet", "quote": ITEM_CHUNKS["imagenet"], "section_page": None, "items": [0]},
        {"chunk_id": "coco", "quote": ITEM_CHUNKS["coco"], "section_page": None, "items": [1]},
    ]}},
}


def test_each_item_with_its_own_anchors_is_sent_and_checked_with_their_chunks_only():
    [subject] = tx._collect_subjects(CARD)
    assert subject.chunk_ids == ["imagenet", "coco"] and subject.item_chunks == (["imagenet"], ["coco"])
    batch_input = tx._build_batch_input([subject], ITEM_CHUNKS)
    assert [item["chunk_ids"] for item in batch_input["subjects"][0]["card_items"]] == [["imagenet"], ["coco"]]
    wired = tx._wire_batch_input(batch_input, batch_input["sources"])
    assert "judged only against those chunks" in wired["sources"]
    row = {"location": subject.location, "item_index": 0, "rule": "R5",
           "card_quote": "Error rates use 10-crop testing", "source_quote": ITEM_CHUNKS["coco"],
           "evidence_relation": "direct_conflict", "detail": "the COCO sentence does not hold for ImageNet"}
    # The COCO sentence is in the subject's chunks but not in the ImageNet item's: it is no evidence for that item.
    with pytest.raises(DecisionError):
        tx._validate_batch_rows([row], {subject.location: subject}, ITEM_CHUNKS)


def test_a_card_whose_anchors_name_no_item_is_sent_as_before():
    card = {"boundary_conditions": CARD["boundary_conditions"], "source_anchor": {"by_field": {"boundary_conditions": [
        {k: v for k, v in a.items() if k != "items"} for a in CARD["source_anchor"]["by_field"]["boundary_conditions"]]}}}
    [subject] = tx._collect_subjects(card)
    assert subject.item_chunks is None
    batch_input = tx._build_batch_input([subject], ITEM_CHUNKS)
    assert all("chunk_ids" not in item for item in batch_input["subjects"][0]["card_items"])
    assert "judged only" not in tx._wire_batch_input(batch_input, batch_input["sources"])["sources"]
