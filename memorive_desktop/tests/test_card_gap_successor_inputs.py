"""A later card-gap pass must retain the evidence supporting every checked rule."""
from hashlib import sha256
from types import SimpleNamespace

import pytest

from memorive.documents.data_review import pdf_assist
from memorive.documents.data_review.service import ReviewService
from memorive.platform.folders import MaterialPlaces
from tests.modules.document_processing.made_pdf import text_pdf


def review(tmp_path):
    root = tmp_path / "jobs" / "sample"
    root.mkdir(parents=True)
    pdf = text_pdf(tmp_path / "sample.pdf", "First: nA=20. Second: nB=40.")
    raw = root / "raw.md"
    raw.write_text("Counts: 5; Percent: 25%. Other: 12.5%. Original subgroup nA=10.", encoding="utf8")
    rules = []
    for key, percent in [("A", "25%"), ("B", "12.5%")]:
        rules.append(dict(rule_id=key, type="percentage", inputs={
            "count": {"raw": "5", "quote": "Counts:"}, "percent": {"raw": percent, "quote": percent}},
            parameters={"unweighted_count": True, "rounding": "nearest"},
            binding_source={"kind": "TEST"}, card_gap_bindings=[
                {"parameter": "denominator", "card_location": key, "pages": [1], "label": "n"+key}]))
    config = {"nodes": {}, "literature_review": {"logic_selected": False, "data_bindings": rules}}
    worker = SimpleNamespace(places=MaterialPlaces(lambda _: root.parent), execution_checkpoint=lambda _: None,
                             bind_artifact=lambda *_: None)
    context = SimpleNamespace(job_id="sample", item_id="item", run_root=root, artifact_root=root/"artifacts",
                              workflow_config=config, source_path=pdf, source_name=pdf.name,
                              source_sha256=sha256(pdf.read_bytes()).hexdigest().upper())
    service = ReviewService(worker, None)
    service.prepare_raw(context, raw)
    service.data(context)
    card = root / "card.md"
    card.write_text("---\nomissions:\n  - location: A\n    status: removed_from_final_card\n    related_anchors: []"
                    "\n  - location: B\n    status: removed_from_final_card\n    related_anchors: []\n---\n# Card\n",
                    encoding="utf8")
    return service, context, card


def report(service, context, card):
    service.card_ready(context, card)
    return service.store.report(service.store.get(context.job_id)["data_report_id"])


def states(value):
    return {check["rule_id"]: check["status"] for check in value["checks"]}


def test_retry_rebuilds_the_two_rules_with_their_original_evidence(tmp_path, monkeypatch):
    service, context, card = review(tmp_path)
    recover = pdf_assist.recover_gap

    def delay_second(*args, gap, **kwargs):
        if gap["rule_id"] == "B":
            kwargs["max_seconds"] = -1
        return recover(*args, gap=gap, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(pdf_assist, "recover_gap", delay_second)
        first = report(service, context, card)
    assert states(first) == {"A": "COMPATIBLE", "B": "INSUFFICIENT_INFORMATION"}
    second = report(service, context, card)
    assert states(second) == {"A": "COMPATIBLE", "B": "COMPATIBLE"}
    assert {r["value"] for r in second["supplemental_records"]} == {"20", "40"}
    assert second["predecessor_report_id"] == first["report_id"]
    assert service.store.report(first["report_id"]) == first
    assert report(service, context, card) == second


@pytest.mark.parametrize("keep_cache", [True, False])
def test_a_changed_card_can_supply_a_new_anchor(tmp_path, keep_cache):
    service, context, card = review(tmp_path)
    first = report(service, context, card)
    assert states(first) == {"A": "COMPATIBLE", "B": "COMPATIBLE"}
    if not keep_cache:
        with service.store.connect() as db:
            db.execute("DELETE FROM review_cache")
    card.write_text(card.read_text("utf8").replace("related_anchors: []",
                    'related_anchors: [{quote: "Original subgroup nA=10."}]', 1), encoding="utf8")
    second = report(service, context, card)
    assert states(second) == {"A": "INCONSISTENT", "B": "COMPATIBLE"}
    assert second["predecessor_report_id"] == first["report_id"]
    assert {r["source"]["kind"] for r in second["supplemental_records"]} == {"RawMD_CARD_ANCHOR", "rawPDF"}
