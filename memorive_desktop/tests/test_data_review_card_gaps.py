"""Numbers a card left out are looked up on the PDF pages they came from (documents/data_review/pdf_assist.py
and ReviewService.card_ready). The paper, its card and its numbers are made up.
"""
from __future__ import annotations

import functools
from hashlib import sha256
from types import SimpleNamespace

import pytest

from memorive.documents.data_review import pdf_assist
from memorive.documents.data_review.service import ReviewService
from memorive.platform.folders import MaterialPlaces

pymupdf = pytest.importorskip("pymupdf")
CARD = """---
omissions:
  - location: key_data[0]
    status: removed_from_final_card
    related_anchors: []
---
# Card
"""
RULE = {"rule_id": "share", "type": "percentage", "inputs": {}, "parameters": {}, "binding_source": {"kind": "TEST"},
        "card_gap_bindings": [{"parameter": "denominator", "card_location": "key_data[0]", "pages": [1], "label": "n"}]}


def pdf(path, text):
    document = pymupdf.open()
    document.new_page().insert_text((72, 72), text)
    document.save(str(path))
    return path


def gap(source):
    return {"rule_id": "share", "parameter": "denominator", "card_omission_id": "omission-1", "reason": "REMOVED",
            "pages": [1], "label": "n", "source_sha256": sha256(source.read_bytes()).hexdigest().upper()}


class Cache(dict):
    """As ReviewStore.cache: the first value saved under a key stays."""

    def __call__(self, key, value=None):
        if value is not None:
            self.setdefault(key, value)
        return self.get(key)


def recover(source, cache, **options):
    return pdf_assist.recover_gap(source, source_sha256=gap(source)["source_sha256"], gap=gap(source), cache=cache, **options)


def test_a_search_that_ran_out_of_time_is_done_again(tmp_path):
    source, cache = pdf(tmp_path / "paper.pdf", "Cells were counted, n = 48."), Cache()
    late = recover(source, cache, max_seconds=-1)
    assert (late["status"], late["reason"], late["retryable"]) == ("UNRESOLVED", "TimeoutError", True)
    found = recover(source, cache)
    assert found["status"] == "RESOLVED" and found["records"][0]["value"] == "48"
    assert recover(source, cache)["cache_reused"] is True


def test_a_number_that_is_not_there_is_looked_for_once(tmp_path, monkeypatch):
    source, cache = pdf(tmp_path / "paper.pdf", "Cells were counted."), Cache()
    assert recover(source, cache)["reason"] == "NO_UNIQUE_LABEL_IN_READ_PAGES"
    monkeypatch.setattr(pymupdf, "open", lambda *_: pytest.fail("opened again"))
    again = recover(source, cache)
    assert again["cache_reused"] is True and "retryable" not in again


def test_a_job_looks_again_when_its_search_ran_out_of_time(tmp_path, monkeypatch):
    """The timed-out search was also remembered for the whole job, so a later run of the job did not look again."""
    root = tmp_path / "core" / "review-1"
    root.mkdir(parents=True)
    source, raw, card = pdf(tmp_path / "paper.pdf", "Cells were counted, n = 48."), root / "raw.md", root / "card.md"
    raw.write_bytes(b"Results. 25 percent of the cells were stained.")
    card.write_bytes(CARD.encode("utf-8"))
    config = {"nodes": {}, "literature_review": {"logic_selected": False, "data_bindings": [RULE]}}
    worker = SimpleNamespace(places=MaterialPlaces(lambda _: root.parent), execution_checkpoint=lambda _: None, bind_artifact=lambda *_: None)
    context = SimpleNamespace(job_id="review-1", item_id="item-1", run_root=root, artifact_root=root / "artifacts", workflow_config=config,
                              source_path=source, source_name=source.name, source_sha256=gap(source)["source_sha256"])
    service = ReviewService(worker, None)
    service.prepare_raw(context, raw)
    service.data(context)

    def outcome():
        service.card_ready(context, card)
        [attempt] = service.store.report(service.store.get("review-1")["data_report_id"])["card_assistance"]
        return attempt["result"]["status"]

    with monkeypatch.context() as patch:
        patch.setattr(pdf_assist, "recover_gap", functools.partial(pdf_assist.recover_gap, max_seconds=-1))
        assert outcome() == "UNRESOLVED"
    assert outcome() == "RESOLVED"
    published = service.store.get("review-1")["data_report_id"]
    service.card_ready(context, card)  # found: nothing is left to do
    assert service.store.get("review-1")["data_report_id"] == published
