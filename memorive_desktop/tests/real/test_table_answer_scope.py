"""Replay an actual supplied table and an answer that understated its received excerpts."""
import json
import os
from pathlib import Path

import pytest


def test_research_answer_reconciles_supplied_table_excerpt_count():
    from memorive.research.workspace.answering import AnswerJob
    from memorive.research.workspace.desktop import ANSWER_SCHEMA
    from memorive.research.workspace.response_contract import bind_evidence

    data = os.environ.get("MEMORIVE_TEST_DATA_DIR")
    if not data or not (Path(data) / "table_answer.json").is_file():
        pytest.skip("requires a recorded research answer and its exact original table excerpts")
    item = json.loads((Path(data) / "table_answer.json").read_text(encoding="utf8"))
    context = item["sent_context"]
    ids = [e["id"] for e in context["evidence"]]
    source_ids = {e["id"] for e in context["evidence"] if e["artifact_id"] == item["table_artifact"]
                  and [e["line_start"], e["line_end"]] in item["ranges_read_from_sent_input"]}
    assert len(source_ids) == item["expected_minimum"] > item["claimed_count"]

    job = AnswerJob.__new__(AnswerJob)
    job.context, job.job, job.received = context, {}, None
    job.response_schema = bind_evidence(ANSWER_SCHEMA, ids)
    job.value = {"answer": item["answer"], "citations": item["citations"]}
    job.check_answer()
    findings = getattr(job, "excerpt_count_corrections", [])
    assert len(findings) == 1
    assert findings[0]["reported"] == item["claimed_count"]
    assert findings[0]["minimum_supplied"] == len(source_ids)
    assert set(findings[0]["excerpt_ids"]) == source_ids
    assert job.citations == item["citations"]
    prefix, final_paragraph = item["answer"].rsplit("\n\n", 1)
    assert job.text.startswith(prefix + "\n\n") and job.text != item["answer"]
    assert str(len(source_ids)) in job.text[len(prefix):]
    # The same source-bound paragraph may be quoted or may refer to actually cited excerpts.
    for text in ("> " + final_paragraph, "\x60\x60\x60text\n" + final_paragraph + "\n\x60\x60\x60",
                 item["cited_statement"], item["supported_count_statement"]):
        job.value = dict(job.value, answer=text)
        job.check_answer()
        assert job.text == text and not job.excerpt_count_corrections
    for text in item["localized_intake_statements"]:
        job.value = dict(job.value, answer=text)
        job.check_answer()
        assert job.text != text and str(len(source_ids)) in job.text
    job.context = dict(context, question=item["comparison_question"])
    job.value = dict(job.value, answer=final_paragraph)
    job.check_answer()
    assert job.text == final_paragraph and not job.excerpt_count_corrections


def test_table_format_descriptions_match_the_actual_table_parts():
    from memorive.research.workspace.answering import AnswerJob
    from memorive.research.workspace.desktop import ANSWER_SCHEMA
    from memorive.research.workspace.response_contract import bind_evidence

    root = os.environ.get("MEMORIVE_TEST_DATA_DIR")
    if not root or not (Path(root) / "table_format_descriptions.json").is_file():
        pytest.skip("requires saved answers describing the number of excerpts containing an original table")
    cases = json.loads((Path(root) / "table_format_descriptions.json").read_text(encoding="utf8"))
    for row in cases:
        job = AnswerJob.__new__(AnswerJob)
        job.received, job.job = None, {}
        job.context = row["sent"]
        job.response_schema = bind_evidence(ANSWER_SCHEMA, [e["id"] for e in job.context["evidence"]])
        job.value = dict(answer=row["answer"], citations=row["citations"])
        job.check_answer()
        assert len(job.excerpt_count_corrections) == 1
        change = job.excerpt_count_corrections[0]
        assert set(change["excerpt_ids"]) == set(row["confirmed_ids"])
        assert change["minimum_supplied"] == len(row["confirmed_ids"]) and change["reported"] == len(row["citations"])
        assert job.text == row["answer"].replace(row["incorrect_clause"], row["accurate_clause"], 1)
        assert job.citations == row["citations"]
        job.value = dict(job.value, answer=job.text)
        job.check_answer()
        assert job.text == job.value["answer"] and not job.excerpt_count_corrections
