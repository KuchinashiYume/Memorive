"""Pages whose OCR succeeded are not paid for again when the user retries a failed job.

A retry is a job of its own, and page OCR results lie in the folder of the job that made them
(CoreModelBridge.ocr). The model is a stand-in that counts its calls.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from memorive.documents.workflow.contracts import DATA_REVIEW_NODE_IDS
from memorive.documents.workflow.model_bridge import CoreModelBridge
from memorive.documents.workflow.worker import CoreVerticalWorker, _CheckpointStore

INGEST = DATA_REVIEW_NODE_IDS[0]
TEXT = "The contact angle rises with temperature in every sample, and the spread stays below two degrees. " * 5
SOURCE = "C" * 64


class Model:
    """Answers one page per call; the pages in `failing` are refused."""

    def __init__(self, *failing):
        self.failing, self.pages = failing, []

    def execute_ocr_image(self, *, image_bytes, **_):
        page = int(image_bytes.decode("ascii").split()[1])
        self.pages.append(page)
        if page in self.failing:
            return {"status": "FAILED", "reason": "OCR_HTTP_429", "requested_model": "stand-in",
                    "execution_receipt": {"response_sha256": "B" * 64, "execution_id": f"refused-{page}"}}
        return {"status": "PASS", "text": f"Page {page}. {TEXT}", "returned_model": "stand-in",
                "requested_model": "stand-in", "finish_reason": "stop",
                "execution_receipt": {"response_sha256": "A" * 64, "execution_id": f"read-{page}"}}


def read_pages(job_folder, model, model_name="stand-in"):
    """OCR of the five pages of one paper, as document processing asks for it; the pages that came back."""
    bridge = CoreModelBridge(
        workflow_config={"nodes": {INGEST: {
            "enabled": True, "profile_ref": "api", "profile_kind": "API", "retry_count": 0,
            "execution_profile": {"service": {"service_id": "stand-in"}, "model": {"model_name": model_name}}}}},
        validation_runner=model, evidence_root=job_folder / "model_calls")
    done = {}
    for page in range(1, 6):
        try:
            done[page] = bridge.ocr("ocr", f"page {page}".encode("ascii"), mime_type="image/png", page_number=page,
                                    source_sha256=SOURCE, data_ownership="self")["text"]
        except Exception:
            pass
    return done


@pytest.fixture
def jobs(tmp_path):
    return tmp_path / "profile" / "core_jobs"


@pytest.fixture
def worker(tmp_path):
    return CoreVerticalWorker(facade=None, inbox=None, profile_root=tmp_path / "profile",
                              workflow_snapshot_provider=dict, executor=None)


def prepare_retry(worker, jobs, job_id, predecessor, resume_from=INGEST):
    folder = jobs / job_id
    definition = {"nodes": [{"node_id": node} for node in DATA_REVIEW_NODE_IDS]}
    job = {"snapshots": {"workflow_definition": {"content": definition}},
           "request": {"core_retry": {"resume_from_node_id": resume_from, "predecessor_job_id": predecessor},
                       "input_hashes": {"input": SOURCE}}}
    worker._prepare_successor_run(job=job, checkpoint=_CheckpointStore(folder, DATA_REVIEW_NODE_IDS), run_root=folder)
    return folder


def test_a_retry_asks_only_for_the_page_that_failed(worker, jobs):
    first = Model(3)
    assert sorted(read_pages(jobs / "job-1", first)) == [1, 2, 4, 5]
    second = Model()
    done = read_pages(prepare_retry(worker, jobs, "job-2", "job-1"), second)
    assert second.pages == [3]
    assert done == {page: f"Page {page}. {TEXT}" for page in range(1, 6)}


def test_pages_are_kept_over_several_retries(worker, jobs):
    read_pages(jobs / "job-1", Model(3, 5))
    read_pages(prepare_retry(worker, jobs, "job-2", "job-1"), Model(5))
    third = Model()
    read_pages(prepare_retry(worker, jobs, "job-3", "job-2"), third)
    assert third.pages == [5]


def test_another_model_reads_every_page(worker, jobs):
    read_pages(jobs / "job-1", Model(3))
    second = Model()
    read_pages(prepare_retry(worker, jobs, "job-2", "job-1"), second, model_name="another")
    assert second.pages == [1, 2, 3, 4, 5]


def test_taking_the_retry_up_again_keeps_its_own_results(worker, jobs):
    """A restart prepares the same job again."""
    read_pages(jobs / "job-1", Model(3))
    folder = prepare_retry(worker, jobs, "job-2", "job-1")
    read_pages(folder, Model())
    prepare_retry(worker, jobs, "job-2", "job-1")
    again = Model()
    assert len(read_pages(folder, again)) == 5 and again.pages == []


def test_a_retry_of_a_job_without_page_ocr_prepares_as_before(worker, jobs):
    (jobs / "job-1").mkdir()
    assert not (prepare_retry(worker, jobs, "job-2", "job-1") / "model_calls").exists()
