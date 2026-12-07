# Sample paper, cards and card versions

A made-up paper in the shape of a real one (He et al. 2016, deep residual nets), three cards of it made by three jobs,
cards of older shapes, a second paper, and the card versions of the two cards as the library keeps them. The tests
of card entries, card versions, locating entries in a paper and the field index read these files. No model,
network or vector store is needed.

`expected.json` says, written by hand from the cards and the paper, what each test should find. Do not fill it from
a program's output. `make_samples.py` writes every other file here again (cards through the card writer); run it
only after changing what the samples hold, and then check `expected.json` by hand.

| File | What it is |
| --- | --- |
| `paper.md` | The paper's cleaned text, with `<!-- memorive:page:N -->` page markers. Its SHA-256 is the paper's source hash. |
| `paper.raw.md` | The raw conversion: the same text and a Table 9 on page 10 that cleaning dropped (`33.33`). |
| `chunks.jsonl` | The paper's passages as document processing writes them (`DOC_5A3E5A3E5A3E5A3E#c0001` to `#c0014`). |
| `cards/a.md`, `cards/a.json` | The first card (job `sample-job-a`), as Markdown and as the same fields in JSON. |
| `cards/b.md` | The second card of the same paper (job `sample-job-b`), of schema version 7: each list item and each comparison has sources of its own (S7). |
| `cards/c.md` | The third card of the same paper (job `sample-job-c`), made again from `b.md` (S5), of schema version 6. |
| `cards/legacy/` | Cards of schema versions 1, 3, 4, 5 and a qualitative v6 card, a card whose header is not YAML, and a reading note that is no card. |
| `paper2/` | A second paper (`DOC_B2B2B2B2B2B2B2B2`) with its text, passages and card. |
| `first_agent_task.json` | The first task an Agent does with Memorive on this paper, with only the card granted as its counterpart: what it should find, where the place is, and where it should stop. |
| `card_versions/` | The library's card versions of the paper: `paper.json` and the record of each of the two cards (`version-1.json`, `version-2.json`). `card_versions()` in `tests/card_entries_samples.py` lays them out as the library does: `<source hash>/paper.json`, and under `v/` `<card_version_id>.json` with the card's bytes as `<card_version_id>.card.md`. The library's path has two hashes in it, too long for Git on Windows in a deep checkout. |

## What each sample is for

**S1 · comparison groups.** `a.md` has five comparisons, `b.md` four. Each has words of its own (`own_words` in
`expected.json`), the same metrics as its neighbours and its own baseline; an entry of one group must not carry
another group's words. The key numbers keep their `sample` and `stat` lines as written. `a.json` gives the same
entries as `a.md`.

**S2 · a number the card left out, a table next to another.** Page 6 holds Table 3 (with `21.43` and the
`10-crop` caption) and Table 4 (with `28.07` and `19.38`) one after the other, so an excerpt of page 6 holds both.
`b.md` did not take VGG-16's `28.07`: it is still in the paper, in Table 4, and gets none of Table 3's conditions.
10-crop testing is the paper's default (section 3: "unless stated otherwise"); Table 4's caption says nothing
else, so it holds there too. `b.md` gives it as the default, anchored on that sentence and on Table 3's caption.

**S3 · the same value in other rows, the wrong page first.** `5.71` stands in three rows: Table 3 ResNet-152, and
Table 4 PReLU-net and ResNet-34 B. One key number of `a.md` quotes its row (`| ResNet-34 B | 21.84 | 5.71 |`),
another only `5.71`: that one has three places, all candidates. The first anchor of `a.md`'s main findings is
page 5 (ImageNet, `21.43`); the COCO numbers (`48.4` under `mAP@.5`, `27.2` under `mAP@[.5, .95]`) are in Table 8
on page 8.

**S4 · several places for one entry.** The main findings of `a.md` quote two rows of one passage (`#c0006`): both
quotes are kept. The first condition of `a.md` stands on the table body (`#c0006`), its caption (`#c0005`) and the
method passage (`#c0003`).

**S7 · each entry its own sources.** In `b.md` every anchor of a list field names the items it supports, and each
comparison has its own anchors. The comparison of Table 4 (`/comparison_context/2`) opens Table 4's caption on page
6 and the section 3 sentence that makes 10-crop testing the default; the COCO sentence ("The detection
implementation is the same for both networks") stands only for the COCO condition (`/boundary_conditions/1`) and
the COCO comparison (`/comparison_context/3`). The shortcut comparison names no anchor. `a.md` and `c.md` are of version 6: every list item reads all its field's
anchors and a comparison has none (`item_scope` in `expected.json`).

**S6 · older cards and text that is no card.** v1 (one place for the whole card, lists written as one text), v3
(`{section_page, chunk_ids}`, a field with a page and no passage, a field with no place), v4 (one comparison
object, no credibility), v5 (credibility, no completion, waiting for review) and a v6 card with no numbers, its
conclusion taken out by the review and the card quarantined. `bad_header.md` and `note.md` are no cards; their
text can still be searched. `paper.raw.md` and `paper2/` are for searching the raw conversion and for keeping a
second paper on the first page of results.

**The first Agent task.** `first_agent_task.json` asks, by paper and for this question only, under which
condition the 5.71% of Table 3 was measured. The answer is entry `/key_data/6` of `b.md` (version 2): Table 3, row
ResNet-152, column top-5 err., page 6, 10-crop testing on ImageNet validation from the table's caption. Table 4, in
the same excerpt, has 5.71 twice in the same column under another condition (single-model results); `b.md` takes
those two rows too. With only the card granted, the answer keeps to the card's quote and what the card says, says
the table was not checked, and stops there; the evidence the card version worked out from the paper (page, table,
row, column, condition) is not given either. No setting changes. Each case names the layers its project holds
(`layers`, `not_granted`): with the paper, the card, the cleaned text and the original; with only the card, the card
and no analysis either. `located` says where the entry's anchor is read back in the cleaned text, and
`card_only.methods` what each of the four reading methods gives with only the card.

**Card versions.** `a.md` is version 1 and `b.md` version 2 (the current one). In version 2 the entries that keep
an id of version 1 are those the rule of the data contract allows: the same source, the same quoted range or
table cell, the same object, metric and qualifiers, one on each side. Version 1's text items and comparisons have
no place of their own (a version 6 card), so version 2's, which have, get new ids with candidates, as does a
reworded paragraph;
version 1's entries that no entry of version 2 keeps are in `not_extracted`. Each entry has its evidence: one
place per anchor, with page, section, table, row, column and condition (the table's caption without its label)
where the tables say so, and code-point ranges in the passage text (the quote, and for a table cell the value and
the row name); an inherited entry's `lineage.matched` pairs its places with its parent's. These relations were
written by hand (`LINEAGE` and `CANDIDATES` in `make_samples.py`); registering the two cards in turn
(`card_versions.py`) gives the same two files, which `tests/test_card_entry_versions.py` checks.

**S5 · the paper carded again.** `c.md` is `b.md` made again: the question reworded on the same sentence, the key
numbers in another order, 48.4 under another unit, 21.43 under another sample (single-crop), PReLU-net's 5.71 left
out and the first boundary condition split in two. `remade` in `expected.json` says, by hand, which entries of
`c.md` keep an id of `b.md`, which only list candidates and why (`value_changed`, `condition_changed`, `split`,
`ambiguous` for the 6.0 that stands in no table cell, `text_similar`), and what `b.md` has that `c.md` keeps
nothing of. `other_source` is `c.md` for an original of the same title whose bytes differ: another paper, every
entry new. Cards delivered twice, registrations cut off, two cards finishing in turn and analyses of older cards
need no files of their own; the tests make them from these cards.
