"""A data review that had not finished goes on after the data folder moved. Its state keeps absolute paths of
the place the folder had before (the text, a saved answer, the products of the main workflow).
"""
from __future__ import annotations

import hashlib
import shutil
from types import SimpleNamespace

import pytest

from memorive.documents.data_review.service import ReviewService
from memorive.documents.workflow.contracts import CoreArtifact, LOGIC_NODE
from memorive.platform.folders import MaterialPlaces

JOB = "review-1"
TEXT = b"Results. 25 percent of the cells were stained."


def service_at(folder):
    places = MaterialPlaces(lambda _: folder)
    job = {"attempt_id": "attempt-1", "control_state": "RUNNING",
           "snapshots": {"workflow_definition": {"content": {}}, "workflow_config": {"content": {}}}}
    item = {"source_name": "paper.md"}
    worker = SimpleNamespace(places=places, execution_checkpoint=lambda _: None, bind_artifact=lambda *_: None,
                             source_path=lambda _: folder / "paper.md",
                             inbox=SimpleNamespace(store=SimpleNamespace(read_item=lambda _: item)),
                             facade=SimpleNamespace(get_job=lambda _: job))
    context = SimpleNamespace(
        job_id=JOB, item_id="item-1", run_root=places.job(JOB), artifact_root=places.products(JOB),
        workflow_config={"nodes": {LOGIC_NODE: {}}, "literature_review": {"logic_selected": False}},
        source_name="paper.md", source_sha256=hashlib.sha256(TEXT).hexdigest().upper())
    return ReviewService(worker, None), context


@pytest.fixture
def before(tmp_path):
    folder = tmp_path / "before"
    (folder / JOB / "artifacts" / "paper").mkdir(parents=True)
    (folder / "raw.md").write_bytes(TEXT)
    service, context = service_at(folder)
    service.prepare_raw(context, folder / "raw.md")
    return service, context, folder


def moved(tmp_path, folder):
    shutil.move(str(folder), str(tmp_path / "after"))
    return service_at(tmp_path / "after")


def test_the_text_is_read_where_the_job_is_now(tmp_path, before):
    service, context = moved(tmp_path, before[2])
    state = service.data(context)
    assert state["data_state"] not in {"FAILED", "RUNNING"} and state["data_report_id"]


def test_the_products_of_the_main_workflow_are_found_where_they_are_now(tmp_path, before):
    service, context, folder = before
    card = context.artifact_root / "paper" / "card.md"
    card.write_bytes(b"card")
    result = SimpleNamespace(metrics={"pages": 1}, artifacts=[
        CoreArtifact("core-card", "CORE_CARD", card, hashlib.sha256(b"card").hexdigest().upper())])
    service.mainline_done(context, result)
    service, context = moved(tmp_path, folder)
    [artifact] = service.restore_result(JOB).artifacts
    assert artifact.path == context.artifact_root / "paper" / "card.md" and artifact.path.read_bytes() == b"card"


def test_a_saved_answer_is_taken_up_where_it_is_now(tmp_path, before):
    service, context, folder = before
    answer = context.run_root / "logic_responses" / "1-segment-1-0.json"
    answer.parent.mkdir()
    answer.write_text("{}", encoding="utf-8")
    service.store.update(JOB, "REQUEST_PREPARED", {"logic_state": "SENDING", "response_path": str(answer)})
    service, _context = moved(tmp_path, folder)
    assert service.store.get(JOB)["reason_code"] == "RESUMING_SAVED_RESPONSE"


def test_a_request_without_a_saved_answer_stays_uncertain(tmp_path, before):
    service, context, folder = before
    service.store.update(JOB, "REQUEST_PREPARED", {
        "logic_state": "SENDING", "response_path": str(context.run_root / "logic_responses" / "1-segment-1-0.json")})
    service, _context = moved(tmp_path, folder)
    assert service.store.get(JOB)["logic_state"] == "UNCERTAIN"


def test_a_deleted_review_database_gets_its_job_back_from_the_document_job_at_the_next_start(tmp_path):
    from memorive.documents.data_review.engine import digest
    from memorive.documents.workflow.contracts import DATA_NODE

    folder = tmp_path / "data"
    products = folder / JOB / "artifacts"
    products.mkdir(parents=True)
    sha256 = hashlib.sha256(TEXT).hexdigest().upper()
    job = {"job_id": JOB, "job_type": "memorive-core", "attempt_id": "attempt-1", "control_state": "SUCCEEDED",
           "snapshots": {"workflow_definition": {"content": {"nodes": [{"node_id": DATA_NODE}]}},
                         "workflow_config": {"content": {"literature_review": {"logic_selected": False}}},
                         "resolved_task_input": {"content": {"item_id": "item-1", "display_name": "paper.md",
                                                             "content_sha256": sha256}}}}

    def started():
        places = MaterialPlaces(lambda _: folder)
        worker = SimpleNamespace(places=places, execution_checkpoint=lambda _: None, bind_artifact=lambda *_: None,
                                 facade=SimpleNamespace(get_job=lambda _: job, list_jobs=lambda: {"jobs": [job]}))
        return ReviewService(worker, None)

    service = started()
    service.store.create(JOB, item_id="item-1", source_sha256=sha256, config=job["snapshots"]["workflow_config"]["content"],
                         logic_selected=False, source_name="paper.md")
    report = {"report_id": "data-" + "a" * 24, "kind": "DATA", "status": "COMPLETED", "color": "GREEN", "scope": {},
              "source_id": JOB, "source_sha256": sha256, "findings": []}
    report["report_sha256"] = digest(report)
    service.store.publish(JOB, report, products=products, binder=lambda _artifact: None)
    for path in service.store.path.parent.glob("literature_review.sqlite3*"):
        path.unlink()

    again = started()

    assert again.reports_brought_up == {"restored": 1, "problems": []}
    assert again.store.get(JOB)["data_report_id"] == report["report_id"] and again.store.report(report["report_id"]) == report
