"""Replay saved research excerpts against page numbers and quantities read from the supplied PDFs."""
import json
import os
from decimal import Decimal
from pathlib import Path
import re
import sqlite3
import unicodedata

import pytest


def _numbers(text):
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"(?<=\d),(?=\d{3}(?:[^\d]|$))", "", text)
    return {Decimal(v) for v in re.findall(r"(?<![\d.])\d+(?:\.\d+)?(?!\d)", text)}


def _records(db, message):
    refs = {}
    for identity in message["evidence_context"]["read"]:
        row = db.execute("SELECT artifact_id,page,line_start,line_end,text FROM chunks WHERE id=?", (identity,)).fetchone()
        source = json.loads(db.execute("SELECT body FROM objects WHERE kind='artifact' AND id=?", (row[0],)).fetchone()[0])
        refs[identity] = dict(id=identity, artifact_id=row[0], page=row[1], line_start=row[2], line_end=row[3],
                              text=row[4], title=source["title"], material_layer=source["material_layer"],
                              document_id=source["document_id"], source_content_hash=source["source_content_hash"])
    return refs


def test_named_pages_and_table_rows_keep_the_original_quantities():
    from memorive.research.workspace.answering import AnswerJob
    from memorive.research.workspace.context_selection import compose
    from memorive.research.workspace.store import packed

    data = os.environ.get("MEMORIVE_TEST_DATA_DIR")
    if not data or os.environ.get("MEMORIVE_TEST_PREPARE") == "1":
        pytest.skip("requires previously processed documents with independently labelled source pages")
    root = Path(data).resolve(strict=True)
    if not (root / "catalog.json").is_file() or not (root / "anchors.json").is_file():
        pytest.skip("requires a saved research catalogue and page anchors")
    anchors = json.loads((root / "anchors.json").read_text(encoding="utf-8"))
    saved = json.loads((root / "catalog.json").read_text(encoding="utf-8"))["research"]["questions"]
    dbfile, = (root / "state").rglob("research_workspace_v1.sqlite3")
    def cost(ref, text):
        return len(packed(AnswerJob.evidence_entry(ref, text))) + 1

    checked = 0
    with sqlite3.connect(dbfile.as_uri() + "?mode=ro&immutable=1", uri=True) as db:
        for paper in anchors["papers"]:
            expected = {Decimal(str(v)) for v in paper.get("answer_values", []) if re.fullmatch(r"\d+(?:\.\d+)?", str(v))}
            if not expected or not paper.get("page"):
                continue
            q = next((q for q in saved.values() if q.get("question") == paper["question"]), None)
            if not q:
                continue
            thread = json.loads(db.execute("SELECT body FROM objects WHERE kind='thread' AND id=?", (q["thread"],)).fetchone()[0])
            message = next(m for m in thread["messages"] if m["id"] == q["answer_id"])
            refs = _records(db, message)
            layer = [r for r in refs.values() if r["material_layer"] == "original" and r["page"] == paper["page"]]
            # A computed difference may be correct without being printed in the table.
            direct = expected & _numbers(" ".join(r["text"] for r in layer))
            if not direct:
                continue
            retained = [refs[r["id"]] for r in message["evidence_context"]["retained"]]
            retained_ids = {r["id"] for r in retained}
            remaining = [r for key, r in refs.items() if key not in retained_ids]
            question = paper["question"]
            if not re.search(r"\b(?:table\s*\d+|page)\b|表\s*\d+|第\s*\d+\s*[页頁]", question, re.I):
                question += f" Cite physical PDF page {paper['page']}."
            room = sum(cost(r, r["text"]) for r in retained)
            shown = compose(retained, remaining, question, message.get("search_words") or [], room, cost)
            original = " ".join(text for ref, text in shown if ref["material_layer"] == "original" and ref["page"] == paper["page"])
            assert direct <= _numbers(original), (paper["page"], direct)
            assert sum(cost(r, text) for r, text in shown) <= room
            checked += 1
    if not checked:
        pytest.skip("no directly printed numerical answer and matching saved question in the supplied data")
