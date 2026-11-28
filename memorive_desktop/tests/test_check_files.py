"""Checks and the user's notes on them kept in the paper's folder (documents/data_review/store.py, DATA_FILES.md).

checks/data.md and data.jsonl are the job's current data review, checks/history/ holds each report as the job
bound it, and review.jsonl what the user wrote about the findings, written before its row; the database is
brought up to those files at the start.
"""
from __future__ import annotations

from contextlib import closing
import json
import sqlite3

import pytest

from memorive.documents.data_review import store as review_store
from memorive.documents.data_review.engine import digest
from memorive.documents.data_review.store import ReviewStore
from memorive.platform.records.lines import read_lines

SOURCE = "c" * 64


def _report(job_id, *finding_texts):
    findings = [{"finding_id": "data-" + digest(text)[:24], "rule_id": "row-percent-3", "statement": text}
                for text in finding_texts]
    value = {"report_id": "data-" + digest(list(finding_texts))[:24], "kind": "DATA", "status": "COMPLETED",
             "color": "YELLOW", "scope": {"tables": 1}, "source_id": job_id, "source_sha256": SOURCE, "findings": findings}
    value["report_sha256"] = digest(value)
    return value


@pytest.fixture
def made(tmp_path):
    reviews = ReviewStore(tmp_path / "core_jobs")
    reviews.create("job_1", item_id="item_1", source_sha256=SOURCE, config={}, logic_selected=False,
                   source_name="Smith 2024 Sleep.pdf")
    products = tmp_path / "core_jobs" / "job_1" / "artifacts"
    return reviews, products


def _paper(products):
    (folder,) = [p for p in products.iterdir() if p.is_dir()]
    return folder


def _publish(reviews, products, report, bound=None):
    reviews.publish("job_1", report, products=products, binder=(bound.append if bound is not None else lambda _a: None))


def test_a_published_check_is_in_checks_and_its_bound_files_in_history(made):
    reviews, products = made
    bound = []
    report = _report("job_1", "The percentages of row 3 do not add up.")
    _publish(reviews, products, report, bound)

    paper = _paper(products)
    history = paper / "checks" / "history"
    assert sorted(a.path.name for a in bound) == sorted([report["report_id"] + ".md", report["report_id"] + ".json"])
    assert all(a.path.parent == history for a in bound)
    assert (paper / "checks" / "data.md").read_bytes() == (history / (report["report_id"] + ".md")).read_bytes()
    lines = read_lines(paper / "checks" / "data.jsonl").records
    assert [line["kind"] for line in lines] == ["report", "finding"]
    assert lines[0]["id"] == report["report_id"] and lines[1]["rule_id"] == "row-percent-3"


def test_a_newer_check_of_the_same_job_becomes_the_current_one(made):
    reviews, products = made
    first, second = _report("job_1", "first"), _report("job_1", "second", "third")
    _publish(reviews, products, first)
    _publish(reviews, products, second)

    paper = _paper(products)
    assert sorted(p.name for p in (paper / "checks" / "history").iterdir()) == sorted(
        f"{r['report_id']}{suffix}" for r in (first, second) for suffix in (".md", ".json"))
    assert len(read_lines(paper / "checks" / "data.jsonl").records) == 3  # the newer report and its two findings


def test_a_note_on_a_finding_goes_to_review_jsonl_before_its_row(made, monkeypatch):
    reviews, products = made
    report = _report("job_1", "The percentages of row 3 do not add up.")
    _publish(reviews, products, report)
    finding = report["findings"][0]["finding_id"]

    reviews.disposition(report["report_id"], finding_id=finding, action="EXPLAINED", reason="Rounding",
                        evidence="Table 2 rounds to one decimal.", operation_id="op_1", products=products)
    (line,) = read_lines(_paper(products) / "review.jsonl").records
    assert (line["id"], line["kind"], line["action"], line["reason"]) == ("op_1", "disposition", "EXPLAINED", "Rounding")
    # The fields every line record has (DATA_FILES.md): written by the user, when the row was.
    assert (line["schema"], line["by"], line["at"]) == (1, {"as": "user", "who": "user"}, line["created_at"])

    def full(path, record):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(review_store, "append", full)
    with pytest.raises(OSError):
        reviews.disposition(report["report_id"], finding_id=finding, action="REOPENED", reason="Not rounding after all",
                            evidence="", operation_id="op_2", products=products)
    assert [d["operation_id"] for d in reviews.dispositions(report["report_id"])] == ["op_1"]


def test_the_notes_come_back_from_the_files_and_old_ones_are_exported_once(made, tmp_path):
    reviews, products = made
    report = _report("job_1", "The percentages of row 3 do not add up.")
    _publish(reviews, products, report)
    finding = report["findings"][0]["finding_id"]
    reviews.disposition(report["report_id"], finding_id=finding, action="DEFERRED", reason="Later", evidence="",
                        operation_id="op_1", products=products)
    # A note an earlier version kept in the database only.
    reviews.disposition(report["report_id"], finding_id=finding, action="NEEDS_MATERIAL", reason="Need the raw data",
                        evidence="", operation_id="op_0", products=None)
    with closing(sqlite3.connect(reviews.path)) as db, db:
        db.execute("DELETE FROM review_dispositions WHERE operation_id='op_1'")  # lost from the database

    first = reviews.bring_up_notes(lambda job: products)
    again = reviews.bring_up_notes(lambda job: products)

    assert (first["restored"], first["exported"]) == (1, 1) and (again["restored"], again["exported"]) == (0, 0)
    assert sorted(d["operation_id"] for d in reviews.dispositions(report["report_id"])) == ["op_0", "op_1"]
    assert sorted(line["id"] for line in read_lines(_paper(products) / "review.jsonl").records) == ["op_0", "op_1"]


def test_products_that_cannot_be_reached_are_passed_over_and_nothing_is_made(made, tmp_path):
    reviews, products = made
    _publish(reviews, products, _report("job_1", "first"))

    def offline(job):
        raise ValueError("STORAGE_LOCATION_OFFLINE")

    assert reviews.bring_up_notes(offline) == {"restored": 0, "exported": 0, "problems": []}
    gone = tmp_path / "elsewhere"
    assert reviews.bring_up_notes(lambda job: gone)["exported"] == 0 and not gone.exists()


def test_a_paper_whose_notes_cannot_be_brought_up_does_not_stop_the_others(made, tmp_path, monkeypatch):
    reviews, products = made
    report = _report("job_1", "first")
    _publish(reviews, products, report)
    reviews.create("job_2", item_id="item_2", source_sha256="d" * 64, config={}, logic_selected=False, source_name="Other.pdf")
    other_products = tmp_path / "core_jobs" / "job_2" / "artifacts"
    other = _report("job_2", "second")
    reviews.publish("job_2", other, products=other_products, binder=lambda _a: None)
    paper, other_paper = _paper(products), _paper(other_products)
    # A line that is JSON with an id but no note, and a note an earlier version kept in the database only.
    (paper / "review.jsonl").write_text('{"id":"x1","kind":"card_note","text":"Looks fine."}\n', encoding="utf-8")
    reviews.disposition(other["report_id"], finding_id=other["findings"][0]["finding_id"], action="DEFERRED",
                        reason="Later", evidence="", operation_id="op_other", products=None)
    real = review_store.append

    def full_for_one(path, record):
        if path.parent == paper:
            raise OSError(28, "No space left on device")
        return real(path, record)

    reviews.disposition(report["report_id"], finding_id=report["findings"][0]["finding_id"], action="DEFERRED",
                        reason="Later", evidence="", operation_id="op_first", products=None)
    monkeypatch.setattr(review_store, "append", full_for_one)
    result = reviews.bring_up_notes(lambda job: products if job == "job_1" else other_products)

    assert any(p.startswith("NOTE_LINE_NOT_USED:x1:") for p in result["problems"])
    assert any(p.startswith("NOTES_NOT_BROUGHT_UP:OSError:") for p in result["problems"])
    assert [line["id"] for line in read_lines(other_paper / "review.jsonl").records] == ["op_other"]
    assert "op_first" not in {line["id"] for line in read_lines(paper / "review.jsonl").records}  # tried again next start


def test_a_report_an_earlier_version_bound_beside_the_products_is_finished_there(made):
    reviews, products = made
    report = _report("job_1", "first")
    paper = ReviewStore.paper_folder(products, reviews.get("job_1"))
    # The earlier version wrote and bound <id>.md, then stopped before the report counted as published.
    (paper / (report["report_id"] + ".md")).write_bytes(review_store.render(report).encode("utf-8"))
    bound = []
    _publish(reviews, products, report, bound)

    assert {a.path.parent for a in bound} == {paper}
    assert not (paper / "checks" / "history").exists() or not any((paper / "checks" / "history").iterdir())
    assert (paper / "checks" / "data.md").is_file()


def test_a_finding_keeps_its_own_kind_in_data_jsonl(made):
    reviews, products = made
    report = _report("job_1", "first")
    report["findings"][0]["kind"] = "CONDITIONAL_NUMERIC_INCONSISTENCY"
    report["report_sha256"] = digest({k: v for k, v in report.items() if k != "report_sha256"})
    _publish(reviews, products, report)
    finding = read_lines(_paper(products) / "checks" / "data.jsonl").records[1]
    assert (finding["kind"], finding["finding_kind"]) == ("finding", "CONDITIONAL_NUMERIC_INCONSISTENCY")


@pytest.mark.skipif(__import__("os").name != "nt", reason="a file held open without delete sharing is a Windows case")
def test_a_newer_check_that_cannot_replace_data_md_leaves_both_current_files_as_they_were(made):
    reviews, products = made
    first = _report("job_1", "The percentages of row 3 do not add up.")
    _publish(reviews, products, first)
    checks = _paper(products) / "checks"
    before = {name: (checks / name).read_bytes() for name in ("data.md", "data.jsonl")}

    with (checks / "data.md").open("rb"), pytest.raises(OSError):  # a viewer has it open: it can be read, not replaced
        _publish(reviews, products, _report("job_1", "Table 2 counts 41 patients, the text says 40."))

    assert {name: (checks / name).read_bytes() for name in before} == before
    assert reviews.get("job_1")["data_report_id"] == first["report_id"]


def test_a_deleted_review_database_gets_the_job_its_reports_and_the_notes_back_from_the_files(made, tmp_path):
    reviews, products = made
    first = _report("job_1", "The percentages of row 3 do not add up.")
    _publish(reviews, products, first)
    newer = _report("job_1", "Table 2 counts 41 patients, the text says 40.")
    _publish(reviews, products, newer)
    reviews.disposition(newer["report_id"], finding_id=newer["findings"][0]["finding_id"], action="DEFERRED",
                        reason="Ask the authors", evidence="", operation_id="op_1", products=products)
    for path in reviews.path.parent.glob("literature_review.sqlite3*"):
        path.unlink()

    again = ReviewStore(tmp_path / "core_jobs")
    started = lambda: again.create("job_1", item_id="item_1", source_sha256=SOURCE, config={}, logic_selected=False,
                                   source_name="Smith 2024 Sleep.pdf")
    brought = again.bring_up_reports([("job_1", started)], lambda job: products)
    notes = again.bring_up_notes(lambda job: products)

    assert brought == {"restored": 2, "problems": []} and notes["restored"] == 1
    assert again.get("job_1")["data_report_id"] == newer["report_id"]  # the one checks/data.jsonl names
    assert again.report(first["report_id"]) == first and again.report(newer["report_id"]) == newer
    assert [d["operation_id"] for d in again.dispositions(newer["report_id"])] == ["op_1"]
    assert again.bring_up_reports([("job_1", started)], lambda job: products)["restored"] == 0  # once


def test_a_report_file_changed_by_hand_is_not_taken_back(made, tmp_path):
    reviews, products = made
    report = _report("job_1", "The percentages of row 3 do not add up.")
    _publish(reviews, products, report)
    history = _paper(products) / "checks" / "history" / (report["report_id"] + ".json")
    history.write_text(history.read_text(encoding="utf-8").replace("row 3", "row 4"), encoding="utf-8")
    for path in reviews.path.parent.glob("literature_review.sqlite3*"):
        path.unlink()

    again = ReviewStore(tmp_path / "core_jobs")
    brought = again.bring_up_reports([("job_1", lambda: None)], lambda job: products)

    assert brought["restored"] == 0 and brought["problems"][0].startswith("REVIEW_REPORT_FILE_NOT_TAKEN:")
    assert again.get("job_1") is None
