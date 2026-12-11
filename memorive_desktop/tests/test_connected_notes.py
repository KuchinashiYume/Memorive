"""The texts a connected app gets for a note (research/workspace/connected_notes.py) and the notes Memorive keeps in it."""
from __future__ import annotations

import random

import pytest

from memorive.research.workspace import connected_notes as notes
from tests.test_connected_sources import Desk

ZH = {"locale": "zh-CN"}

CARD = """---
title: Coated fibres
research_question: Does a coating slow fouling?
method:
- dip coating
- filtration
key_results: The rise fell to 1.8 kPa per day.
boundary_conditions: []
source_anchor:
  paper_id: P1
key_data:
- metric: pressure rise
  value: 1.8
  unit: kPa per day
  sample: coated
  danger: Unverified value; check the source before citing.
field_credibility:
  key_results: {credibility: unknown, danger: Unverified field; check the source before citing.}
schema_version: 5
---

<!-- body -->
"""


@pytest.fixture
def desk(tmp_path):
    made = Desk(tmp_path)
    yield made
    made.ws.close()


def test_a_card_is_readable():
    text = notes.readable(CARD, ZH)
    assert "Does a coating slow fouling?" in text and "- dip coating\n- filtration" in text
    # The number with what it measures and on what; no anchor, so no place, and nothing was checked.
    assert "- **1.8 kPa per day** pressure rise — coated\n  尚未定位 · 未核对，引用前请看原文" in text
    assert "The rise fell to 1.8 kPa per day.\n\n*未核对，引用前请看原文*" in text and "本卡片未提取到局限条目。" in text
    assert text.startswith("*卡片版本 ") and "schema_version" not in text and "paper_id" not in text and "---" not in text


def test_an_analysis_kept_as_json_is_readable():
    text = notes.readable('```json\n{"main_claims": [{"claim": "It slowed.", "page": 2}], "notes": ["a", "b"], "empty": []}\n```', ZH)
    assert text.splitlines() == ["- **main claims**", "  - **claim**: It slowed.", "  - **page**: 2", "- **notes**", "  - a", "  - b"]
    assert notes.readable("# As it is\n", ZH) == "# As it is\n"


@pytest.mark.parametrize("markdown, markup", [
    ("# A & B", "<h1>A &amp; B</h1>"),
    ("one\ntwo\n\nthree", "<p>one<br>two</p>\n<p>three</p>"),
    ("**bold** *soft* `a<b`", "<p><strong>bold</strong> <em>soft</em> <code>a&lt;b</code></p>"),
    ("- a\n- b\n  - c\n- d", "<ul>\n<li>a\n</li>\n<li>b\n<ul>\n<li>c\n</li></ul>\n</li>\n<li>d\n</li></ul>"),
    ("1. a\n2. b", "<ol>\n<li>a\n</li>\n<li>b\n</li></ol>"),
    ("> said\n> so", "<blockquote><p>said<br>so</p></blockquote>"),
    ("```\nx < y\n```", "<pre>x &lt; y</pre>"),
    ("rate $k_1$ here", '<p>rate <span class="math">$k_1$</span> here</p>'),
    ("$$\na=b\n$$", '<pre class="math">$$a=b$$</pre>'),
    ("| a | b |\n|---|---|\n| 1 | 2 |", "<table><tbody><tr><th>a</th><th>b</th></tr><tr><td>1</td><td>2</td></tr></tbody></table>"),
    ("[p. 2](zotero://open-pdf/library/items/PDF00001?page=2&annotation=ANNO0001)",
     '<p><a href="zotero://open-pdf/library/items/PDF00001?page=2&amp;annotation=ANNO0001">p. 2</a></p>'),
    ("[x](javascript:alert(1)) <script>", "<p>[x](javascript:alert(1)) &lt;script&gt;</p>"),
    ("a * b * c and 2*3", "<p>a * b * c and 2*3</p>"),
    ("  ## Result\nIt held.", "<h2>Result</h2>\n<p>It held.</p>"),  # a heading that is set in was looked at without end
    ("- a\n- b\n # Next", "<ul>\n<li>a\n</li>\n<li>b\n</li></ul>\n<h1>Next</h1>"),
    ("[`code`](https://a.b)", '<p><a href="https://a.b"><code>code</code></a></p>'),
])
def test_markdown_becomes_the_html_of_a_zotero_note(markdown, markup):
    assert notes.to_html(markdown) == markup


def test_any_markdown_ends():
    pieces = ["#", "##", " ", "  ", "    ", "- ", "1. ", ">", "|", "---", "```", "$$", "$", "`", "**", "*", "word", "[a](https://b.c)", "\n", "\n\n", "\t", "\x00", "0"]
    turn = random.Random(7)
    for _ in range(3000):
        assert isinstance(notes.to_html("".join(turn.choice(pieces) for _ in range(turn.randrange(1, 14)))), str)


def test_a_text_of_a_model_fetches_nothing_when_an_app_shows_it():
    said = notes.inert("Great![1] ![x](https://a.b/?q=1) ![y][r] <img src='https://a.b'> <iframe/> H<sub>2</sub>O, a<b, a < b, <!-- c -->")
    assert said == "Great! [1] ! [x](https://a.b/?q=1) ! [y][r] < img src='https://a.b'> < iframe/> H<sub>2</sub>O, a< b, a < b, <!-- c -->"
    sources = [{"title": "T <img src=https://a.b> ![z](https://a.b)", "place": "p. 1", "link": link} for link in ("obsidian://open?x", "[[a", None)]
    note = notes.answer_note("what is ![x](https://a.b) <img src=https://a.b>", "![x](https://a.b)", sources, ZH)
    assert "![" not in note and "<img" not in note and note.count("obsidian://open?x") == 1


def test_the_line_in_a_note_is_found_whatever_the_editor_made_of_it():
    mine = notes.to_html("# T\n\nText with $x$.")
    first = notes.note_html(mine, ZH, "<p>My own.</p>")
    # As the note editor writes it again: no line breaks, no comments, other tags around the words.
    again = first.replace("\n", "").replace("<em>", '<span style="x"><em>').replace("</em>", "</em></span>").replace("<hr>", "<hr/>")
    for text in (first, again):
        above, own = notes.split_note(text)
        assert notes.text_hash(above) == notes.text_hash(mine) and notes.plain(own) == "My own."
    assert notes.split_note("<p>Another note</p>") is None


# notes Memorive keeps up to date

def prepared(desk, existing="", note="NOTE0001"):
    [document] = desk.documents()
    return document, desk.connections.writeback_prepare(desk.library["id"], document["id"], note, existing, None, "html")


def written(desk, plan, host_text, note="NOTE0001"):
    return desk.connections.writeback_ack(desk.library["id"], plan["id"], plan["text_hash"], host_text=host_text, host_note_id=note)


def test_a_zotero_note_is_readable_and_the_readers_text_stays(desk):
    desk.bring(desk.library, items=[desk.paper(abstract="They coated **fibres**.")])
    document, plan = prepared(desk)
    assert plan["text"].startswith('<div data-schema-version="9"><h1>Coated fibres</h1>') and "<pre>" not in plan["text"]
    assert '<a href="zotero://open-pdf/library/items/PDF00001">' in plan["text"] and '<a href="https://doi.org/10.1/x">' in plan["text"]
    assert "SOURCE_SUMMARY" not in plan["text"] and "<!--" not in plan["text"]  # the note editor drops comments
    written(desk, plan, plan["text"])
    edited = plan["text"].replace("\n", "").replace("<p></p></div>", "<p>I doubt it.</p></div>")  # saved by the editor, with a line of the reader's
    _, again = prepared(desk, edited)
    assert again["status"] == "PREPARED" and again["text"].count("I doubt it.") == 1
    written(desk, again, again["text"])


def test_a_readers_change_above_the_line_is_not_overwritten(desk):
    desk.bring(desk.library, items=[desk.paper(abstract="They coated fibres.")])
    _, plan = prepared(desk)
    written(desk, plan, plan["text"])
    _, conflict = prepared(desk, plan["text"].replace("They coated fibres.", "I changed this."))
    assert (conflict["status"], conflict["reason"]) == ("CONFLICT", "USER_EDITED_MANAGED_BLOCK")
    _, conflict = prepared(desk, "<p>Everything else is gone.</p>")
    assert conflict["reason"] == "MANAGED_BLOCK_REMOVED"
    with pytest.raises(ValueError, match="WRITEBACK_HOST_NORMALIZATION_CONFLICT"):
        _, other = prepared(desk, note="NOTE0002")
        written(desk, other, "<p>not what was planned</p>", "NOTE0002")


PICTURE = '<p><img alt="" data-attachment-key="ABCD2345" width="300" height="200"></p>'


@pytest.mark.parametrize("own", [PICTURE, PICTURE + "<p>mine</p>"])
def test_a_picture_the_reader_put_below_the_line_stays(desk, own):
    # Zotero removes a picture from its library when no note shows it any more.
    desk.bring(desk.library, items=[desk.paper(abstract="They coated fibres.")])
    _, plan = prepared(desk)
    written(desk, plan, plan["text"])
    _, again = prepared(desk, plan["text"].replace("<p></p></div>", own + "</div>"))
    assert again["status"] == "PREPARED" and again["text"].count(PICTURE) == 1


def test_a_picture_the_reader_put_above_the_line_is_not_overwritten(desk):
    desk.bring(desk.library, items=[desk.paper(abstract="They coated fibres.")])
    _, plan = prepared(desk)
    written(desk, plan, plan["text"])
    _, conflict = prepared(desk, plan["text"].replace("<hr>", PICTURE + "<hr>", 1))
    assert (conflict["status"], conflict["reason"]) == ("CONFLICT", "USER_EDITED_MANAGED_BLOCK")


def test_a_note_that_had_only_a_picture_keeps_it(desk):
    desk.bring(desk.library, items=[desk.paper(abstract="They coated fibres.")])
    _, plan = prepared(desk, PICTURE)
    assert plan["status"] == "PREPARED" and plan["text"].count(PICTURE) == 1


def test_a_note_of_version_1_takes_the_new_form(desk):
    from memorive.research.workspace.store import digest
    desk.bring(desk.library, items=[desk.paper()])
    [document] = desk.documents()
    begin, end = f"<!-- memo:{document['id']}:start -->", f"<!-- memo:{document['id']}:end -->"
    inside = "\n<div><pre>## old</pre></div>\n"
    identity = "wb_" + digest([desk.library["id"], document["id"], "NOTE0001"])[:28]
    desk.ws.store.put("connector_writeback", identity, "default", {"managed_hash": digest(inside)})
    _, plan = prepared(desk, "<p>Mine.</p>" + begin + inside + end)
    assert plan["status"] == "PREPARED" and "## old" not in plan["text"] and "Mine." in notes.split_note(plan["text"])[1]


def test_an_obsidian_note_keeps_its_block(desk):
    (desk.vault / "a.md").write_text("# A\n\nThe coating slowed fouling.\n", encoding="utf-8")
    desk.bring(desk.notes, items=[{"title": "Coated fibres", "path": "a.md", "authors": ["Lin"], "year": "2024"}])
    document = next(d for d in desk.documents() if d["connection_id"] == desk.notes["id"])
    plan = desk.connections.writeback_prepare(desk.notes["id"], document["id"], "Memorive/a.md", "Mine.\n")
    assert plan["text"].startswith("Mine.\n") and "Lin (2024)" in plan["text"] and "SOURCE_SUMMARY" not in plan["text"]
    desk.connections.writeback_ack(desk.notes["id"], plan["id"], plan["text_hash"])
    again = desk.connections.writeback_prepare(desk.notes["id"], document["id"], "Memorive/a.md", plan["text"] + "More of mine.\n")
    assert again["status"] == "PREPARED" and "More of mine." in again["text"]
