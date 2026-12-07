"""What the card review checks each part against, and the places it lists as having no quote.

A key number is checked against the whole paper, since its sample or comparator can be named anywhere, as in a
caption. A comparison is checked against its own anchors and the tables of its groups, each with the captions
beside it, in a batch without the subjects checked against the whole paper; in a paper over a batch's size, every
shard of a key number holds its own chunk. A chunk a table caption heads comes with the caption and the column
heads between. A stated lead over a cited work that the table gives to another work in the same column is worked
out, not asked of the model; a relative lead or one on a split the table does not name is left to the review. Every
anchor of a content field or comparison without a quote is listed in the report as a warning, with the items it
stands for and why. The cards and tables below are synthetic.
"""
from __future__ import annotations

from memorive.documents.card_review import transcription as tx

ROWS = [
    {"chunk_id": "P#c1", "text": "We train on 30 images per class.", "section_path": "2 Method", "block_type": "paragraph"},
    {"chunk_id": "P#c2", "text": "Ours beats the best result of [3] by 2.2%.", "section_path": "3 Results",
     "block_type": "paragraph"},
    {"chunk_id": "P#c3", "text": "Table 1. Accuracy (%) at 30 images per class.", "section_path": "3 Results",
     "block_type": "figure_caption"},
    {"chunk_id": "P#c4", "text": "| Bo et al. [3] | 81.4 |\n| Yang et al. [17] | 84.3 |\n| Ours | 86.5 |",
     "section_path": "3 Results", "block_type": "table"},
    {"chunk_id": "P#c5", "text": "Ours reaches 86.5% at 30 images per class.", "section_path": "3 Results",
     "block_type": "paragraph"},
    {"chunk_id": "P#c6", "text": "| Bo et al. [3] | 70.0 |\n| Ours | 75.0 |", "section_path": "4 Transfer",
     "block_type": "table"},
]


def _card(**extra):
    card = {
        "key_data": [
            {"value": "2.2", "unit": "%", "metric": "lead over [3]", "quote": "Ours beats the best result of [3] by 2.2%.",
             "sample": "sample/control: Ours | comparator: Bo et al. [3]", "stat": "n: Not given",
             "chunk_id": "P#c2", "needs_review": True},
            {"value": "86.5", "unit": "%", "metric": "accuracy", "quote": "Ours reaches 86.5% at 30 images per class.",
             "sample": "sample/control: Ours | comparator: Not given", "stat": "significance: Not given",
             "chunk_id": "P#c5", "needs_review": True},
        ],
        "source_anchor": {"by_field": {
            "method": [{"chunk_id": "P#c1", "quote": "We train on 30 images per class.", "items": [0]},
                       {"chunk_id": "P#c1", "quote": None, "items": [1], "quote_gap": "several_passages"}],
            "key_results": [{"chunk_id": "P#c5", "quote": None}],
        }},
        "method": ["30 images per class", "A softmax classifier on fixed features"],
        "key_results": "Ours leads.",
    }
    card.update(extra)
    return card


def _scopes(card):
    return {s.location: [cid.rsplit("#", 1)[-1] for cid in s.chunk_ids] for s in tx._review_subjects(card, ROWS)}


def test_a_key_number_is_checked_against_the_whole_paper():
    scopes = _scopes(_card())
    # Its sample or comparator can be named anywhere, as in a caption (He 2016: the COCO validation set).
    assert scopes["key_data[0]"] == scopes["key_data[1]"] == ["c1", "c2", "c3", "c4", "c5", "c6"]


def test_a_comparison_is_checked_against_its_anchors_and_the_tables_of_its_groups():
    comparison = {"object": "Ours versus Bo et al. [3]", "condition": "30 images per class", "groups": ["Ours", "Bo et al. [3]"],
                  "scale": "accuracy (%)", "time": "Not given",
                  "anchors": [{"chunk_id": "P#c5", "quote": "Ours reaches 86.5% at 30 images per class."}]}
    card = _card(comparison_context=[comparison, {"object": "Not given", "groups": []}])
    subject = next(s for s in tx._review_subjects(card, ROWS) if s.location == "comparison_context[0]")
    assert [cid.rsplit("#", 1)[-1] for cid in subject.chunk_ids] == ["c5", "c3", "c4", "c6"]
    # Its parts as the review reads them, without those that say "not given".
    assert '"condition": "30 images per class"' in subject.value_text and "time" not in subject.value_text
    # A comparison with nothing to check is no subject.
    assert "comparison_context[1]" not in _scopes(card)


def test_anchors_without_a_quote_are_listed_with_their_items_and_why():
    card = _card(comparison_context=[{"object": "Ours versus Bo et al. [3]", "groups": ["Ours"],
                                      "anchors": [{"chunk_id": "P#c4", "quote": None, "quote_gap": "copy_failed"}]}])
    found = [(p.kind, p.severity, p.location, p.chunk_id, p.detail) for p in tx._quote_gap_problems(card)]
    assert found == [
        ("quote_gap", "warn", "by_field.method.anchors[1]", "P#c1", "第 1 项；缺原句：这一处综合了几段原文，这段里没有哪一句能单独支撑"),
        ("quote_gap", "warn", "by_field.key_results.anchors[0]", "P#c5", "缺原句：卡片没有记下原因"),
        ("quote_gap", "warn", "comparison_context[0].anchors[0]", "P#c4", "缺原句：补抄原句的调用失败"),
    ]


def test_a_stated_lead_the_table_gives_to_another_work_is_found():
    [(row, problem)] = tx._table_lead_conflicts(_card(), ROWS)
    # The text says 2.2 over [3]; in the table 86.5 is 5.1 over [3] and 2.2 over [17].
    assert (row["location"], row["rule"], row["evidence_relation"]) == ("key_data[0]", "R4", "direct_conflict")
    assert row["card_quote"] == "comparator: Bo et al. [3]"
    assert row["source_quote"] == ROWS[3]["text"]
    assert (problem.kind, problem.severity, problem.chunk_id) == ("R4", "error", "P#c4")
    assert "差 2.2 的是 [17]（86.5 − 84.3）" in problem.detail


def test_a_lead_the_table_bears_out_is_not_found():
    for stated in ("by 5.1%", "by 5%"):                    # 86.5 - 81.4, also as rounded to whole points
        card = _card()
        card["key_data"][0]["quote"] = f"Ours beats the best result of [3] {stated}."
        assert tx._table_lead_conflicts(card, ROWS) == []
    card = _card()
    card["key_data"][0]["quote"] = "Ours beats [3] and [17] by 2.2%."    # two works: whose lead is not said
    assert tx._table_lead_conflicts(card, ROWS) == []


def test_subjects_checked_against_the_whole_paper_are_batched_apart():
    texts = {row["chunk_id"]: row["text"] for row in ROWS}
    whole = tx._Subject("by_field.author_conclusion", "author_conclusion", "No data were reported.", list(texts))
    near = [tx._Subject("comparison_context[0]", "comparison_context", "{}", ["P#c5", "P#c4"]),
            tx._Subject("key_data[0]", "key_data", "{}", ["P#c2"])]
    batches = tx._partition_batch_subjects([near[0], whole, near[1]], texts)
    assert [[s.location for s in batch] for batch in batches] == [
        ["comparison_context[0]", "key_data[0]"], ["by_field.author_conclusion"]]
    # With no subject over the whole paper, or only such subjects, the batches are as before.
    assert len(tx._partition_batch_subjects(near, texts)) == 1


def test_every_shard_of_a_key_number_in_a_long_paper_holds_its_own_chunk_and_caption():
    # 40 chunks of 2,000 characters: the paper is over a batch's 48,000, so the key number is checked in shards.
    rows = [{"chunk_id": f"L#c{i:02d}", "text": f"Paragraph {i}. ".ljust(2000, "x"), "section_path": "4 Results",
             "block_type": "paragraph"} for i in range(40)]
    rows[6]["text"] = "Table 2. Detection on the COCO validation set.".ljust(2000)
    rows[7]["text"] = "Ours improves mAP by 6.0 points.".ljust(2000)
    card = {"key_data": [{"value": "6.0", "unit": "points", "metric": "mAP gain", "quote": "Ours improves mAP by 6.0 points.",
                          "sample": "sample/control: COCO validation set", "stat": "n: Not given", "chunk_id": "L#c07",
                          "needs_review": True}]}
    texts = {row["chunk_id"]: row["text"] for row in rows}
    batches = tx._partition_batch_subjects(tx._review_subjects(card, rows), texts)
    shards = [[cid.rsplit("#", 1)[-1] for cid in s.chunk_ids] for batch in batches for s in batch]
    assert len(shards) == 2
    # Each shard has the number's sentence and the caption before it, and the rest of the paper is split between them.
    assert all({"c06", "c07"} <= set(shard) for shard in shards)
    assert sorted({cid for shard in shards for cid in shard}) == [f"c{i:02d}" for i in range(40)]
    assert all(sum(len(texts["L#" + cid]) for cid in shard) <= tx.NODE04_BATCH_MAX_SOURCE_CHARS for shard in shards)


def test_the_rows_of_a_table_come_with_its_caption_and_column_heads():
    rows = [
        {"chunk_id": "P#c1", "text": "Table 5. Results against the leading two methods.", "section_path": "5 Results",
         "block_type": "figure_caption"},
        {"chunk_id": "P#c2", "text": "Acc % [22] [27] [21] Ours", "section_path": "5 Results", "block_type": "paragraph"},
        {"chunk_id": "P#c3", "text": "Mean 74.3 82.2 82.8 79.0 # won 0 11 6 3", "section_path": "5 Results",
         "block_type": "paragraph"},
        {"chunk_id": "P#c4", "text": "Ours is 3.2% lower than [27].", "section_path": "5 Results", "block_type": "paragraph"},
    ]
    card = {"source_anchor": {"by_field": {"key_results": [
                {"chunk_id": "P#c3", "quote": "Mean 74.3 82.2 82.8 79.0", "items": [0]},
                {"chunk_id": "P#c4", "quote": "Ours is 3.2% lower than [27].", "items": [1]}]}},
            "key_results": ["The mean is 79.0% against 82.8% for [21].", "Ours is 3.2% below [27]."]}
    [subject] = tx._review_subjects(card, rows)
    short = lambda ids: [cid.rsplit("#", 1)[-1] for cid in ids]
    assert short(subject.chunk_ids) == ["c1", "c2", "c3", "c4"]
    # The rows get the caption and the heads; the text after them is read on its own.
    assert [short(ids) for ids in subject.item_chunks] == [["c1", "c2", "c3"], ["c4"]]
    # A chunk after a whole table chunk is the text after the table and gets nothing (ROWS: c5 after table c4).
    assert _scopes(_card())["by_field.key_results"] == ["c5"]


def _lead_case(quote, table, caption=None):
    """A key number stating the lead, its paragraph, an optional caption, and the table, all in "3 Results"."""
    rows = [{"chunk_id": "P#c1", "text": quote, "section_path": "3 Results", "block_type": "paragraph"}]
    if caption is not None:
        rows.append({"chunk_id": "P#c2", "text": caption, "section_path": "3 Results",
                     "block_type": "figure_caption"})
    rows.append({"chunk_id": f"P#c{len(rows) + 1}", "text": table, "section_path": "3 Results",
                 "block_type": "table"})
    card = {"key_data": [{"value": "1", "unit": "%", "metric": "lead", "quote": quote,
                          "sample": "comparator: [3]", "stat": "n: Not given", "chunk_id": "P#c1",
                          "needs_review": True}]}
    return card, rows


# Guards against flagging a lead the text states as a relative improvement.
def test_a_relative_lead_is_left_to_the_review():
    table = "\n".join([
        "| Smith et al. [12] | 41.0 |",
        "| Bo et al. [3] | 30.0 |",
        "| Ours | 25.2 |",
    ])
    card, rows = _lead_case("Ours reduces the error of [3] by 16% relative.", table)
    assert tx._table_lead_conflicts(card, rows) == []


# Guards against flagging a lead on a split the table never says it measures.
def test_a_lead_on_a_split_its_table_does_not_name_is_left_to_the_review():
    table = "\n".join([
        "| Bo et al. [3] | 58.5 |",
        "| Li et al. [9] | 61.0 |",
        "| Ours | 62.3 |",
    ])
    quote = "On the test server we improve over [3] by 1.3 points."
    card, rows = _lead_case(quote, table, caption="Table 1. Accuracy on the validation set.")
    assert tx._table_lead_conflicts(card, rows) == []
    card, rows = _lead_case(quote, table, caption="Table 1. Accuracy on the test server.")
    found = tx._table_lead_conflicts(card, rows)
    assert len(found) == 1
    assert "差 1.3 的是 [9]" in found[0][1].detail


# Guards against flagging a lead rounded to one digit less than the table's numbers.
def test_a_lead_within_one_unit_of_its_last_digit_holds():
    table = "\n".join([
        "| Bo et al. [3] | 84.3 |",
        "| Yang et al. [17] | 84.35 |",
        "| Ours | 87.15 |",
    ])
    card, rows = _lead_case("Ours beats [3] by 2.8%.", table)
    assert tx._table_lead_conflicts(card, rows) == []


# Guards against dropping a number with a hyphen-minus and reading one with U+2212 as positive.
def test_both_minus_signs_are_read():
    quote = "Ours improves over [3] by 3.0 points."
    for negative in ("-2.0", "\u22122.0"):
        table = "\n".join([
            f"| Bo et al. [3] | {negative} |",
            "| Li et al. [9] | 4.0 |",
            "| Ours | 1.0 |",
        ])
        card, rows = _lead_case(quote, table)
        assert tx._table_lead_conflicts(card, rows) == []


# Guards against pairing an own number with a number taken from a different column.
def test_numbers_are_paired_within_a_column():
    table = "\n".join([
        "| Bo et al. [3] | 60.0 | 70.0 |",
        "| Yang et al. [17] | 50.0 | 80.0 |",
        "| Ours | 82.2 | 65.0 |",
    ])
    card, rows = _lead_case("Ours beats [3] by 2.2%.", table)
    assert tx._table_lead_conflicts(card, rows) == []


# A row whose cells a PDF reader merged still gives its numbers by column (Zeiler 2014 table 4).
def test_a_row_whose_cells_were_merged_is_still_read_by_column():
    table = "\n".join([
        "| | | |",
        "|---|---|---|",
        "| Bo et al. [3] | \u2212 | 81.4 ± 0.33 |",
        "| Yang et al. [17] | 73.2 | 84.3 |",
        "| Non-pretrained convnet | 22.8 ± 1.5 | 46.5 ± 1.7 |",
        "| ImageNet-pretrained convnet 83.8 ± 0.5 86.5 ± 0.5 | | |",
    ])
    card, rows = _lead_case(
        "Ours beats the best result for 30 images per class from [3] by 2.2%.", table)
    found = tx._table_lead_conflicts(card, rows)
    assert len(found) == 1
    assert "差 2.2 的是 [17]（86.5 \u2212 84.3）" in found[0][1].detail
