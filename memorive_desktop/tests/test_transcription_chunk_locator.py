import json

import pytest

from memorive.documents.card_review import transcription as tx
from memorive.documents.card_states import DecisionError


@pytest.mark.parametrize("mode", ["second", "spanning", "first", "missing", "propagated"])
def test_review_and_replay_record_the_chunk_containing_the_quote(mode):
    sources = {"one": "First observation.", "two": "Later measurement was 12."}
    subject = tx._Subject("by_field.key_results", "key_results", "Recorded 19.", ["one", "two"])
    quote = {"first": sources["one"], "missing": None,
             "spanning": sources["one"] + "\n\n" + sources["two"]}.get(mode, sources["two"])
    row = {"location": subject.location, "item_index": 0, "rule": "R1", "card_quote": "Recorded 19.",
           "source_quote": quote, "evidence_relation": "missing_from_given_chunks" if mode == "missing" else "direct_conflict"}
    if mode == "spanning":
        try:
            tx._validate_batch_rows([row], {subject.location: subject}, sources)
        except DecisionError:
            return
        pytest.fail("source locator spans two chunks")
    problem, = tx._validate_batch_rows([row], {subject.location: subject}, sources)
    if mode == "propagated":
        target = subject._replace(location="by_field.method", field="method")
        problems = tx._propagate_literal_direct_conflicts([problem], [subject, target], sources,
                                                          [subject.location, target.location])
        problem = next(item for item in problems if item.location == target.location)
    assert problem.chunk_id == ("two" if mode in {"second", "propagated"} else "one"), "source locator"
    assert json.loads(problem.quote)["source_quote"] == quote
