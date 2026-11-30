"""Check a saved model reply whose original-page citation ended halfway through its source paragraph."""
import json
import os
from pathlib import Path

import pytest


def test_page_lookup_links_to_the_supplied_continuation_with_the_reported_value():
    from memorive.research.workspace.answering import AnswerJob
    from memorive.research.workspace.desktop import ANSWER_SCHEMA
    from memorive.research.workspace.response_contract import bind_evidence

    root = os.environ.get("MEMORIVE_TEST_DATA_DIR")
    if not root or not (Path(root) / "split_page_answer.json").is_file():
        pytest.skip("requires an actual page answer and an independently identified source continuation")
    case = json.loads((Path(root) / "split_page_answer.json").read_text(encoding="utf8"))
    source, next_part = case["source"], case["continuation"]
    evidence = case["sent"]["evidence"]
    by_id = {r["id"]: r for r in evidence}
    assert by_id[source]["line_end"] + 1 == by_id[next_part]["line_start"]
    assert case["printed_amount"] in by_id[next_part]["text"] and case["printed_amount"] not in by_id[source]["text"]
    job = AnswerJob.__new__(AnswerJob)
    job.received, job.job = None, {}

    def check(text, ids, supplied=evidence):
        job.response_schema = bind_evidence(ANSWER_SCHEMA, [r["id"] for r in supplied])
        job.value = dict(answer=text, citations=ids)
        job.context = dict(question=case["sent"]["question"], evidence=supplied)
        job.check_answer()
        assert job.value == dict(answer=text, citations=ids)
        return job.text, job.citations

    text, ids = check(case["answer"], case["cited"])
    assert ids == [*case["cited"], next_part]
    # The new link belongs directly to a quotation from this source, even when a
    # different paragraph happens to state the same number.
    import re
    marker = "[" + str(ids.index(next_part) + 1) + "]"
    position = text.index(marker)
    assert text[:position] + text[position + len(marker):] == case["answer"]
    quoted = re.search(r'["“「‘]([^"”」’\n]+)["”」’]$', text[:position])
    assert quoted and " ".join(quoted[1].split()) in " ".join(by_id[next_part]["text"].split())
    assert case["printed_amount"] in quoted[1]
    assert job.passage_reference["cited"] == source and job.passage_reference["continuation"] == next_part
    assert check(text, ids) == (text, ids)
    correct = [next_part if i == source else i for i in case["cited"]]
    assert check(case["answer"], correct) == (case["answer"], correct)
    without = [r for r in evidence if r["id"] != next_part]
    assert check(case["answer"], case["cited"], without) == (case["answer"], case["cited"])
    # An interrupted legacy job has no reliable record of the sent request.
    job.received = {"saved": True}
    assert check(case["answer"], case["cited"]) == (case["answer"], case["cited"])
