"""Build the reusable test library once or check an existing copy without inference."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

import pytest

from fixture_files import checkpoint_databases, clone, digest, make_read_only, stage, verify
from fixture_processing import configure, process_paper, product, read_json, save_json
from fixture_research import check_named_tables, prepare_research, review_answer
from fixture_publications import prepare_publications
from fixture_session import annotate_reports, prepare_session


def inputs(folder):
    papers = {digest(path): path for path in sorted(folder.iterdir()) if path.is_file() and path.suffix.lower() == ".pdf"}
    assert papers, "no PDF files in the input directory"
    if (folder / "anchors.json").exists():
        anchors = read_json(folder / "anchors.json")
        assert {p["sha256"] for p in anchors["papers"]} == set(papers), "anchors must describe the supplied PDFs"
    else:
        anchors = {"papers": [{"sha256": value, "question": f"What does the paper in {path.name} report? Cite a source page.",
                               "answer_values": []} for value, path in papers.items()]}
    return papers, anchors


def record_papers(api, work, papers, jobs):
    from memorive.platform.folders.places import MaterialPlaces
    from memorive.platform.folders.policy import ProfileFolderManager

    places = MaterialPlaces(ProfileFolderManager(work / "state/profile").path_for)
    offered = api.call("memo.library_list", {})["items"]
    output = []
    for sha, path in papers.items():
        job = jobs[sha]["job"]
        summary = read_json(places.job(job) / "core_execution_summary.json")
        terminal = read_json(places.job(job) / "worker_terminal_receipt.json")
        assert terminal["status"] == "SUCCEEDED" and "09_HUMAN_FINAL" in terminal["completed_node_ids"]
        children = {r["kind"]: r for r in offered if r["document_id"].casefold() == "doc_" + sha}
        row = {"sha256": sha, "name": path.name, "paper_id": summary["paper_id"], "job": job,
               "raw_hash": children["CORE_RAW_DOCUMENT"]["content_hash"].casefold(),
               "nodes": terminal["completed_node_ids"], "card_id": children["CORE_CARD"]["id"],
               "card_hash": children["CORE_CARD"]["content_hash"].casefold(),
               "analysis_id": children["CORE_ANALYSIS"]["id"], "analysis_hash": children["CORE_ANALYSIS"]["content_hash"].casefold()}
        output.append(row)
    return output


def record_review(api, work, papers):
    # Exercise the same external-open and confirmation entry points. The viewer reads the real file
    # and checks its digest without creating an interactive desktop window.
    from memorive.platform.windows_paths import plain_path
    selected = os.environ.get("MEMORIVE_TEST_REVIEW_DOCUMENT_SHA")
    confirmed = next((r for r in papers if r["sha256"] == selected), papers[0])
    hashes = []
    def read_file(path, verb=None):
        path = Path(path).resolve(strict=True)
        assert verb == "open" and plain_path(path).is_relative_to(plain_path(work.resolve()))
        hashes.append(digest(path))
    with patch.object(api, "_open_externally", read_file):
        api.open_library_core_artifact(confirmed["card_id"])
        api.open_library_core_artifact(confirmed["analysis_id"])
    assert hashes == [confirmed["card_hash"], confirmed["analysis_hash"]]
    receipt = api.call("library.confirm_core_review", {"artifact_id": confirmed["card_id"]})
    assert receipt["review"]["review_confirmed"]
    return {"confirmed": receipt["artifact_id"], "manifest": receipt["review"]["review_manifest_sha256"],
            "pending_job": next((p["job"] for p in papers if p != confirmed), None)}


def cold_open(fixture, desktop, temporary, result, *, exercise=None):
    copy = temporary / "opened"
    clone(fixture, copy)
    env = dict(os.environ)
    for key in ("CODEX_HOME", "CLAUDE_CONFIG_DIR", "MEMORIVE_TEST_CODEX_HOME", "MEMORIVE_TEST_CLAUDE_CONFIG_DIR"):
        env.pop(key, None)
    support = Path(__file__).parent.resolve()
    for key, folder in (("HOME", "home"), ("USERPROFILE", "home"), ("LOCALAPPDATA", "local"), ("APPDATA", "appdata")):
        target = temporary / folder
        target.mkdir(exist_ok=True)
        env[key] = str(target)
    env.update(MEMORIVE_TEST_COLD_OPEN="1", MEMORIVE_TEST_MODEL_PORTS="11434,1234",
               PYTHONPATH=os.pathsep.join(filter(None, (str(support / "offline"), env.get("PYTHONPATH")))),
               HTTP_PROXY="http://127.0.0.1:9", HTTPS_PROXY="http://127.0.0.1:9", ALL_PROXY="http://127.0.0.1:9",
               NO_PROXY="localhost,127.0.0.1,::1")
    command = [sys.executable, str(support / ("fixture_exercises.py" if exercise else "fixture_cold.py")),
               str(copy), str(desktop), str(result)]
    if exercise:
        command.append(exercise)
    subprocess.run(command,
                   check=True, env=env, timeout=600)
    verify(fixture)


def build_checkpoint(work, desktop, data):
    papers, anchors = inputs(data)
    logic = os.environ.get("MEMORIVE_TEST_LOGIC_DOCUMENT_SHA", next(iter(papers)))
    with product(work, desktop) as api:
        refs = configure(api, work)
        jobs = {sha: process_paper(api, path, work, logic_review=(sha == logic)) for sha, path in papers.items()}
        documents = record_papers(api, work, papers, jobs)
        reports = annotate_reports(api, documents)
        review = record_review(api, work, documents)
        research = prepare_research(api, work, anchors, refs, project_name=os.environ.get("MEMORIVE_TEST_PROJECT_NAME", "Document evidence"))
        if all(p.get("oracle") for p in anchors["papers"]):
            research = review_answer(api, work, research, refs, anchors)
        research = check_named_tables(api, work, research, anchors, refs)
        discussion = prepare_session(api, work, research, refs)
        publications = prepare_publications(api, work, documents, anchors, research, refs)
        catalog = {"schema_version": 1, "papers": documents, "research": research, "paper_review": review,
                   "reports": reports, "session": discussion, "publications": publications, "models": refs, "manual_oracles": (data / "anchors.json").is_file()}
    save_json(work / "build-catalog.json", catalog)


@pytest.mark.timeout(21600)
def test_prepare_supplied_document_library(tmp_path):
    if os.environ.get("MEMORIVE_TEST_PREPARE") != "1":
        pytest.skip("fixture building requires real --prepare")
    data = Path(os.environ["MEMORIVE_TEST_DATA_DIR"]).resolve(strict=True)
    target = Path(os.environ["MEMORIVE_TEST_FIXTURE_OUT"]).resolve()
    desktop = Path(__file__).resolve().parents[2]
    out = Path(os.environ["MEMORIVE_TEST_RUN_DIR"])
    papers, anchors = inputs(data)
    if target.exists():
        verify(target)
        assert {r["sha256"] for r in read_json(target / "catalog.json")["papers"]} == set(papers)
        cold_open(target, desktop, tmp_path, out / "cold_readback.json")
        return
    work = Path(os.environ.get("MEMORIVE_FIXTURE_CHECKPOINT", target.with_name(target.name + ".building"))).resolve()
    work.mkdir(parents=True, exist_ok=True)
    marker = work / ".fixture-build.json"
    binding = {"inputs": sorted(papers), "writer": os.environ["MEMORIVE_TEST_WRITER"],
               "reviewer": os.environ["MEMORIVE_TEST_REVIEWER"], "embedding": os.environ["MEMORIVE_TEST_EMBEDDING"]}
    if marker.exists():
        assert read_json(marker) == binding, "checkpoint belongs to a different selection of files or models"
    else:
        assert not any(work.iterdir()), "choose a new checkpoint directory"
        save_json(marker, binding)
    # The product owns process-wide native SQLite and vector clients. Let its process exit before
    # verifying that no absolute locator can fall back to the original build directory on Windows.
    subprocess.run([sys.executable, str(Path(__file__).resolve()), str(work), str(desktop), str(data)], check=True)
    catalog = read_json(work / "build-catalog.json")
    checkpoint_databases(work)
    staging = target.with_name(target.name + ".candidate-" + digest(work / "build-catalog.json")[:12])
    if not staging.exists():
        stage(work, data, staging, catalog)
    else:
        verify(staging)
        assert read_json(staging / "catalog.json") == catalog
    # The original build root cannot answer a stale absolute locator during this test.
    hidden = work.with_name(work.name + ".unavailable")
    assert work.parent == hidden.parent and not hidden.exists() and read_json(marker) == binding
    import time
    for attempt in range(20):
        try:
            work.rename(hidden)
            break
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(1)
    try:
        cold_open(staging, desktop, tmp_path, out / "cold_readback.json")
    finally:
        hidden.rename(work)
    make_read_only(staging)
    staging.rename(target)
    assert verify(target)


@pytest.mark.timeout(900)
def test_frozen_library_opens_at_a_new_root(tmp_path):
    if os.environ.get("MEMORIVE_TEST_PREPARE") == "1":
        pytest.skip("the preparation case performs the initial cold open")
    configured = os.environ.get("MEMORIVE_TEST_DATA_DIR")
    if not configured:
        pytest.skip("MEMORIVE_TEST_DATA_DIR is not set")
    cold_open(Path(configured).resolve(strict=True), Path(__file__).resolve().parents[2], tmp_path,
              Path(os.environ["MEMORIVE_TEST_RUN_DIR"]) / "cold_readback.json")

if __name__ == "__main__":
    work, desktop, data = (Path(arg).resolve(strict=True) for arg in sys.argv[1:4])
    sys.path[:0] = [str(desktop / "source"), str(desktop / "product/desktop")]
    build_checkpoint(work, desktop, data)
