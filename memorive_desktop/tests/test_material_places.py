"""Where the files of document jobs lie, and how a product is named and found again.

A job has a folder of its own; its product files are named by locators, core-artifact:<job>:<path below the
products folder>. The worker writes them, the library and the discovery index read them, a retry takes the
card of the job before. What each of them does with a locator it cannot use is part of these cases.
"""
from __future__ import annotations

import hashlib
import json
import re
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

from memorive.documents.library.core_products import CoreProducts
from memorive.documents.workflow.contracts import CoreArtifact, Core_NODE_IDS
from memorive.documents.workflow.worker import CoreVerticalWorker, _CheckpointStore
from memorive.platform.folders import MaterialPlaces, ProfileFolderManager
from memorive.research.discovery import indexing
from memorive.research.discovery.work_index import WorkIndex

JOB = "job-1"
CARD = json.dumps({"title": "Growth of K12", "doi": "10.1234/k12"}).encode("utf-8")
GOOD = f"core-artifact:{JOB}:paper/card.json"
MISSING = f"core-artifact:{JOB}:paper/gone-card.json"
OTHER_JOB = "core-artifact:job-2:paper/card.json"
OUTSIDE = f"core-artifact:{JOB}:../card.json"


def sha(data):
    return hashlib.sha256(data).hexdigest().upper()


@pytest.fixture
def jobs(tmp_path):
    """The folder of all jobs, with the products of job-1: a card, and the same file just outside them."""
    folder = tmp_path / "profile" / "core_jobs"
    (folder / JOB / "artifacts" / "paper").mkdir(parents=True)
    (folder / JOB / "artifacts" / "paper" / "card.json").write_bytes(CARD)
    (folder / JOB / "card.json").write_bytes(CARD)
    return folder


@pytest.fixture
def worker(tmp_path):
    return CoreVerticalWorker(facade=None, inbox=None, profile_root=tmp_path / "profile",
                              workflow_snapshot_provider=dict, executor=None)


def test_every_job_has_a_folder_and_its_products_lie_in_it(tmp_path, jobs):
    places = MaterialPlaces(ProfileFolderManager(tmp_path / "profile").path_for)
    assert places.job(JOB).samefile(jobs / JOB) and places.products(JOB).samefile(jobs / JOB / "artifacts")
    assert places.product_file(JOB, GOOD).read_bytes() == CARD
    assert not places.product_file(JOB, MISSING).exists()
    assert [places.product_file(JOB, locator) for locator in (OTHER_JOB, OUTSIDE, "paper/card.json")] == [None] * 3


def test_only_places_py_knows_where_the_files_of_a_job_lie():
    """Another place to keep products in, such as a library on another disk, is added there."""
    source = Path(__file__).resolve().parents[1] / "source" / "memorive"
    layout = re.compile(r"""["']core_jobs["']|\(\s*["']Core_JOBS["']|["']core-artifact:|["']artifacts["']\s*\)?\.resolve|/ ?["']artifacts["']""")
    knowing = {path.relative_to(source).as_posix() for path in source.rglob("*.py")
               if path.parts[len(source.parts)] != "exams" and layout.search(path.read_text(encoding="utf-8"))}
    assert knowing == {"platform/folders/places.py"}


def test_the_worker_names_a_product_by_its_place_below_the_products(worker, jobs):
    bound = {}
    worker.facade = SimpleNamespace(get_job=lambda _: {"artifact_bindings": [], "version": 1},
                                    bind_artifact=lambda job_id, **row: bound.update(row, job_id=job_id))
    context = SimpleNamespace(job_id=JOB, artifact_root=jobs / JOB / "artifacts")
    worker.bind_artifact(context, CoreArtifact("core-card", "CORE_CARD", jobs / JOB / "artifacts/paper/card.json", sha(CARD)))
    assert (bound["job_id"], bound["locator"]) == (JOB, GOOD)
    with pytest.raises(ValueError, match="Core_ARTIFACT_OUTSIDE_JOB_ROOT"):
        worker.bind_artifact(context, CoreArtifact("core-card", "CORE_CARD", jobs / JOB / "card.json", sha(CARD)))


def library_result(tmp_path, locator):
    """The file the library shows for a finished job with this one product, or the error it shows instead."""
    def write(path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding="utf-8")

    job = {"job_id": JOB, "job_type": "memorive-core", "control_state": "SUCCEEDED", "display_name": "Paper",
           "artifact_bindings": [{"artifact_id": "core-card", "locator": locator, "sha256": sha(CARD)}]}
    library = CoreProducts(
        service=SimpleNamespace(call=lambda method, params: {"jobs": [job]} if method == "list_jobs" else job),
        profile_path=lambda name: tmp_path / "profile" / {"Core_JOBS": "core_jobs", "INBOX": "inbox"}[name],
        state_dir=tmp_path / "state", write_json_file=write, is_reparse_point=lambda path: path.is_junction())
    [row] = library.rows()
    shown = Path(row["private_path"])
    if shown.is_relative_to(tmp_path / "state"):  # the note that stands for a job whose files cannot be shown
        return json.loads(shown.read_text(encoding="utf-8"))["error_code"]
    return shown.name


@pytest.mark.parametrize("locator, shown", [
    (GOOD, "card.json"),
    (f"core-artifact:{JOB}:paper\\card.json", "card.json"),
    (OTHER_JOB, "Core_LIBRARY_RUNTIMEERROR"),
    ("paper/card.json", "Core_LIBRARY_RUNTIMEERROR"),
    (OUTSIDE, "Core_LIBRARY_RUNTIMEERROR"),
    (f"core-artifact:{JOB}:paper//card.json", "Core_LIBRARY_RUNTIMEERROR"),
    (f"core-artifact:{JOB}:C:/card.json", "Core_LIBRARY_RUNTIMEERROR"),
    (MISSING, "Core_LIBRARY_FILENOTFOUNDERROR"),
])
def test_the_library_shows_a_product_or_says_why_not(tmp_path, jobs, locator, shown):
    assert library_result(tmp_path, locator) == shown


@pytest.mark.parametrize("locator, found", [
    (GOOD, True), (OTHER_JOB, False), ("paper/card.json", False), (OUTSIDE, False), (MISSING, False)])
def test_the_discovery_index_passes_over_a_locator_it_cannot_use(tmp_path, jobs, locator, found):
    job = {"job_id": JOB, "job_type": "memorive-core", "control_state": "SUCCEEDED", "source_sha256": "A" * 64,
           "artifact_bindings": [{"artifact_id": "core-card", "locator": locator, "sha256": sha(CARD)}]}
    runtime = SimpleNamespace(
        root=tmp_path / "research", work_index=WorkIndex(tmp_path / "index"),
        host=SimpleNamespace(
            profile_path=lambda name: tmp_path / "profile" / {"Core_JOBS": "core_jobs", "INBOX": "inbox"}[name],
            service=SimpleNamespace(call=lambda method, params: {"jobs": [job]} if method == "list_jobs" else job)))
    indexing.backfill(runtime)
    with closing(runtime.work_index.connect()) as db:
        aliases = {row[0] for row in db.execute("SELECT alias FROM aliases")}
    assert ("doi:10.1234/k12" in aliases) is found


def retry_with(worker, jobs, locator):
    """Prepare a retry from the context pack, which takes the card of job-1."""
    job_1 = {"control_state": "SUCCEEDED", "artifact_bindings": [
        {"artifact_id": "core-card", "locator": locator, "sha256": sha(CARD)}]}
    worker.facade = SimpleNamespace(get_job=lambda _: job_1)
    folder = jobs / "job-2"
    job = {"snapshots": {"workflow_definition": {"content": {"nodes": [{"node_id": node} for node in Core_NODE_IDS]}}},
           "request": {"core_retry": {"resume_from_node_id": "06_CONTEXT_PACK", "predecessor_job_id": JOB},
                       "input_hashes": {"input": "A" * 64}}}
    worker._prepare_successor_run(job=job, checkpoint=_CheckpointStore(folder), run_root=folder)
    return (folder / "core_stages" / "05_admitted_card.md").read_bytes()


def test_a_retry_takes_the_card_of_the_job_before(worker, jobs):
    assert retry_with(worker, jobs, GOOD) == CARD


@pytest.mark.parametrize("locator, error", [
    (OTHER_JOB, "Core_ROLLBACK_CARD_LOCATOR_INVALID"), ("paper/card.json", "Core_ROLLBACK_CARD_LOCATOR_INVALID"),
    (OUTSIDE, "Core_ROLLBACK_CARD_LOCATOR_INVALID")])
def test_a_retry_refuses_a_card_outside_the_products(worker, jobs, locator, error):
    with pytest.raises(ValueError, match=error):
        retry_with(worker, jobs, locator)


def test_a_retry_needs_the_card_file(worker, jobs):
    with pytest.raises(FileNotFoundError):
        retry_with(worker, jobs, MISSING)


# ── the files of research material ──────────────────────────────────────────────────────────────────

def test_the_files_of_research_material_are_found_where_they_are_now(tmp_path):
    """A record keeps absolute paths; the workspace may have moved, a project's own folder stays where it is."""
    from memorive.research.workspace.material_files import MaterialFiles
    workspace = tmp_path / "now" / "workspace"
    (workspace / "attachments").mkdir(parents=True)
    (workspace / "attachments" / "note.md").write_bytes(b"note")
    (tmp_path / "outside.md").write_bytes(b"outside")
    files = MaterialFiles(SimpleNamespace(root=workspace))
    before = tmp_path / "before" / "workspace"
    attachment = {"kind": "attachment", "path": str(before / "attachments/note.md"), "root": str(before / "attachments")}
    assert files.path(attachment) == files.document(attachment) == workspace / "attachments/note.md"
    assert (files.folder(attachment), files.original(attachment), files.extraction(attachment)) == (
        workspace / "attachments", None, None)
    own = {"kind": "source", "path": str(before / "note.md"), "root": str(before)}
    assert (files.path(own), files.folder(own)) == (before / "note.md", before)
    with pytest.raises(ValueError, match="SOURCE_ROOT_UNAVAILABLE"):
        files.document(own)
    with pytest.raises(ValueError, match="EVIDENCE_OUTSIDE_WORKSPACE"):
        files.document({"kind": "attachment", "path": str(tmp_path / "outside.md"), "root": str(tmp_path)})
    assert files.folder({"kind": "derived", "path": str(workspace / "note.md")}) == workspace
    with pytest.raises(ValueError, match="EVIDENCE_STALE"):
        files.extraction(dict(attachment, extraction_path=str(workspace / "gone.pages.json")))
