"""Replay a question with identically worded notes in two different original tables."""
import json
import os
from pathlib import Path

import pytest


def test_named_table_uses_the_note_from_its_own_cells():
    from memorive.research.workspace.answering import AnswerJob
    from memorive.research.workspace.context_selection import compose
    from memorive.research.workspace.store import packed

    data = os.environ.get("MEMORIVE_TEST_DATA_DIR")
    if not data or not (Path(data) / "table_notes.json").is_file():
        pytest.skip("requires two independently identified original tables with matching notes")
    case = json.loads((Path(data) / "table_notes.json").read_text(encoding="utf8"))
    original = {r["id"]: r for r in case["read"]}
    found = [original[i] for i in case["search_prefix"]]
    read = [r for i, r in original.items() if i not in case["search_prefix"]]

    def cost(ref, text):
        return len(packed(AnswerJob.evidence_entry(ref, text))) + 1

    room = case["context_room"]
    def evidence(question, limit):
        result = compose(found, read, question, case["words"], limit, cost)
        assert sum(cost(r, t) for r, t in result) <= limit
        return {r["id"]: t for r, t in result}

    target, other = case["target"], case["other"]
    focused = evidence(case["question"], room)
    assert target["mark"] + " " + case["note"] in focused[target["id"]]
    assert target["printed_header"] in focused[target["caption_id"]]
    assert other["id"] not in focused
    spacious = sum(cost(r, r["text"]) for r in original.values())
    assert other["id"] not in evidence(case["question"], spacious)
    for question in case["comparisons"]:
        result = evidence(question, spacious)
        assert case["note"] in result[target["id"]]
        assert other["mark"] + " " + case["note"] in result[other["id"]]
    assert list(original.values()) == case["read"]
