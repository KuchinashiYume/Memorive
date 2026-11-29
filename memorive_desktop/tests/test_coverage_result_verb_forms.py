"""Inflections of an existing result verb use the same source-bound lexical evidence in the answer view."""
import hashlib

import pytest

from memorive.research.workspace import answer_coverage as coverage


class Store:
    def get(self, kind, identity):
        return {"state":"active", "title":"Counts", "chunks":1, "kind":"attachment", "document_id":"D"}


@pytest.mark.parametrize("phrase, expected", [
    ("increased by 4", True), ("decreased by 4", True),
    ("were increasing", True), ("were decreasing", True),
    ("can increase by 4", True), ("can decrease by 4", True),
    ("were recorded", False), ("were recorded. A new marker decreased", False),
])
def test_answer_coverage_preserves_a_real_result_signal(phrase, expected):
    plan = coverage.plan("Compare these two studies", ["A"])
    text = "Sample replicate counts " + phrase + "."
    reference = {"id":"D#c1", "artifact_id":"A", "document_id":"D","text":text,
                 "content_hash":hashlib.sha256(text.encode()).hexdigest()}
    snapshot = coverage.snapshot(Store(), plan, [reference], [reference], [reference])
    cell = next(f for f in snapshot["facets"] if f["id"]=="sample")["sources"][0]
    actual = cell["candidate_basis"]["D#c1"]["basis"]
    assert actual == ("strict_span_candidate" if expected else "local_keyword_candidate"), (
        "configured result verb lost during token normalization", phrase, actual
    )
    assert cell["status"] == "partial" and cell["semantic_relevance"] == "not_assessed"
    assert snapshot["scientific_sufficiency"] == "not_assessed"
    assert cell["retained_ids"] == ["D#c1"] and cell["matched_ids"] == ["D#c1"]
