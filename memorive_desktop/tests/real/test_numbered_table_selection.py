"""Fit a physically verified table among competing, source-bound excerpts from a real paper."""
import json
import os
from pathlib import Path
import re
import sqlite3
import unicodedata

import pytest


def test_question_about_a_numbered_table_keeps_its_source_rows():
    data = os.environ.get("MEMORIVE_TEST_DATA_DIR")
    if not data or os.environ.get("MEMORIVE_TEST_PREPARE") == "1":
        pytest.skip("this test replays the research excerpts of a frozen document library")
    root = Path(data).resolve(strict=True)
    if not (root / "anchors.json").exists():
        pytest.skip("a manually recorded PDF page and table label are required")
    from memorive.research.workspace.answering import AnswerJob
    from memorive.research.workspace.context_selection import compose
    from memorive.research.workspace.store import packed

    anchors = json.loads((root / "anchors.json").read_text(encoding="utf-8"))
    catalog = json.loads((root / "catalog.json").read_text(encoding="utf-8"))
    tables = [p for p in anchors["papers"] if re.fullmatch(r"(?:Table|表)\s*[sS]?\d+(?:\.\d+)*[A-Za-z]?",
                                                           p.get("location", ""), flags=re.I)]
    if not tables:
        pytest.skip("supplied PDF anchors contain no numbered table")
    dbfile, = (root / "state").rglob("research_workspace_v1.sqlite3")
    cost = lambda ref, text: len(packed(AnswerJob.evidence_entry(ref, text))) + 1
    with sqlite3.connect(dbfile.as_uri() + "?mode=ro&immutable=1", uri=True) as db:
        for paper in tables:
            journal = next(e for e in catalog["research"]["questions"].values() if e["question"] == paper["question"])
            raw = db.execute("SELECT body FROM objects WHERE kind='thread' AND id=?", (journal["thread"],)).fetchone()
            message = next(m for m in json.loads(raw[0])["messages"] if m["id"] == journal["answer_id"])
            refs = []
            for identity in message["evidence_context"]["read"]:
                chunk = db.execute("SELECT artifact_id,page,line_start,line_end,text FROM chunks WHERE id=?", (identity,)).fetchone()
                artifact = json.loads(db.execute("SELECT body FROM objects WHERE kind='artifact' AND id=?", (chunk[0],)).fetchone()[0])
                refs.append(dict(id=identity, artifact_id=chunk[0], page=chunk[1], line_start=chunk[2],
                                 line_end=chunk[3], text=chunk[4], title=artifact["title"], material_layer=artifact["material_layer"],
                                 document_id=artifact["document_id"], source_content_hash=artifact["source_content_hash"]))
            numbered = re.sub(r"\s+", "", paper["location"].casefold())
            acceptable = [r for r in refs if r["material_layer"] == "original" and r["page"] == paper["page"]
                          and numbered in re.sub(r"\s+", "", unicodedata.normalize("NFKC", r["text"]).casefold())
                          and ("<tr" in r["text"].casefold() or "|" in r["text"])
                          and any(term.casefold() in r["text"].casefold() for term in paper.get("terms", []))]
            assert acceptable, "the selected PDF table is missing from its original page in the index"
            table = min(acceptable, key=lambda ref: cost(ref, ref["text"]))
            competitors = [r for r in refs if r["id"] != table["id"]]
            room = cost(table, table["text"])
            chosen = compose(competitors[:6], [table, *competitors[6:]], paper["question"], [], room, cost)
            assert (table, table["text"]) in chosen, (paper["location"], paper["page"])
            assert sum(cost(r, text) for r, text in chosen) <= room
