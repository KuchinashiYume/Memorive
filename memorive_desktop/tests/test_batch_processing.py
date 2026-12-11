"""A batch of a connection's papers processed only where needed (research/workspace/batch_processing.py): the preview
says of each paper what it would take, and only the person's commit queues the papers that can run, once. The settings
are real and the job shape is the one the inbox freezes (build_core_execution_snapshot); the library's card list and
the inbox are stand-ins. No model is called.
"""
from __future__ import annotations

import hashlib
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from memorive.desktop.current_task.workflow_mapping import build_core_execution_snapshot
from memorive.desktop.settings.contracts import default_settings
from memorive.research.workspace.service import ResearchWorkspace
from test_workflow_embedding_split import _add_api_model, _node

PAPERS = {"done": "Growth of K12 at 37 C", "elsewhere": "Growth of K12 in rich medium", "offline": "K12 on a removable drive",
          "scan": "A scanned K12 paper", "new": "K12 doubles in twenty minutes", "also": "K12 counted by flow cytometry"}


class Batch:
    def __init__(self, root):
        self.ws = ResearchWorkspace(root / "workspace", catalog=lambda: [])
        self.folder = root / "papers"
        self.folder.mkdir()
        for name, title in PAPERS.items():
            (self.folder / f"{name}.md").write_text(f"# {title}\n\n" + "It doubled at 37 C. " * 40, encoding="utf-8")
        self.connection = self.ws.connections.save("default", "Papers", "folder", str(self.folder))["id"]
        brought = self.ws.connections.preview(self.connection, paths=[f"{name}.md" for name in PAPERS])
        self.ws.connections.commit(brought["id"], brought["preview_hash"])
        self.ids = {d["title"]: d["id"] for d in self.ws.store.list("connector_document", "default")}  # a file's title is its name
        self.settings = default_settings()
        _add_api_model(self.settings, config_id="deepseek", model_name="deepseek-v4-pro")
        _add_api_model(self.settings, config_id="elsewhere", model_name="another-model")
        _node(self.settings, "card_distill")["profile_ref"] = "deepseek"
        _node(self.settings, "transport_review")["profile_ref"] = "elsewhere"
        self.revision, self.submitted = 1, []
        self.ws.connections.processing_plan = lambda: build_core_execution_snapshot(self.settings, settings_revision=self.revision)
        elsewhere = self.hash("elsewhere")
        self.ws.connections.has_card = lambda sha256: sha256 == elsewhere  # the same file made into a card through the inbox
        self.ws.connections.processing_submit = lambda document, request: self.submitted.append(document["id"]) or {
            "item_id": "item_" + document["id"], "job_id": None, "state": "QUEUED"}

    def hash(self, name):
        return hashlib.sha256((self.folder / f"{name}.md").read_bytes()).hexdigest()

    def document(self, name):
        return self.ws.store.get("connector_document", self.ids[name])

    def change(self, name, **fields):
        self.ws.store.put("connector_document", self.ids[name], "default", dict(self.document(name), **fields))

    def preview(self, *names):
        return self.ws.call("memo.connection_batch_preview", {"connection_id": self.connection,
                                                              "source_ids": [self.ids[n] for n in names or PAPERS]}, desktop=True)

    def commit(self, batch, *names):
        chosen = {"source_ids": [self.ids[n] for n in names]} if names else {}
        return self.ws.call("memo.connection_batch_commit", {"batch_id": batch["id"], "batch_hash": batch["batch_hash"], **chosen},
                            desktop=True)

    def actions(self):
        return self.ws.store.list("connector_action", "default")


REFS = {"card_ref": {"source_sha256": "A" * 64, "job_id": "job_done", "artifact_id": "core-card", "sha256": "B" * 64},
        "source_ref": {"job_id": "job_done", "source_sha256": "A" * 64, "chunks_ref": {"artifact_id": "core-chunks", "sha256": "C" * 64}}}


@pytest.fixture
def batch(tmp_path):
    made = Batch(tmp_path)
    made.change("done", processing={"item_id": "item_done", "job_id": "job_done", "state": "HANDED_OFF", "control_state": "SUCCEEDED",
                                    "card_analysis_refs": REFS})
    (made.folder / "offline.md").unlink()  # its drive is not plugged in
    made.change("scan", needs_ocr=True)  # pages without text, as bringing a scanned PDF in records it
    yield made
    made.ws.close()


def test_the_preview_says_of_each_paper_what_it_takes_and_runs_nothing(batch):
    preview = batch.preview()
    rows = {r["source_id"]: r for r in preview["papers"]}
    paper = {name: rows[batch.ids[name]] for name in PAPERS}
    assert [paper[n]["status"] for n in PAPERS] == ["reuse", "reuse", "missing", "missing", "ready", "ready"]
    assert paper["done"]["card"] == REFS and "card" not in paper["elsewhere"]  # an analysis is asked of the card made
    assert paper["offline"]["missing"] == [{"code": "ORIGINAL_OFFLINE"}]
    assert paper["scan"]["missing"] == [{"code": "OCR_MODEL_REQUIRED", "step": "01_DOCUMENT_INGEST"}]
    assert preview["plan"]["kind"] == "base_card" and not {"07_ANALYSIS", "08_JUDGMENT_CROSS_CHECK"} & {
        s["step"] for s in preview["plan"]["steps"]}
    assert paper["new"]["models"] == [{"step": "03_CARD_DISTILL", "where": "api", "service": "deepseek"},
                                      {"step": "04_CARD_CROSS_CHECK", "where": "api", "service": "elsewhere"}]
    assert "cost" not in preview and "cost" not in paper["new"]  # no estimate of what it costs
    assert preview["counts"] == {"reuse": 2, "running": 0, "missing": 2, "ready": 2}
    assert batch.actions() == [] and batch.submitted == []


def test_only_the_papers_chosen_that_can_run_are_queued_once(batch):
    preview = batch.preview()
    with pytest.raises(ValueError, match="BATCH_SELECTION_INVALID"):
        batch.commit(preview, "new", "offline")
    committed = batch.commit(preview, "new")
    [action] = batch.actions()
    assert committed["queued"] == [{"source_id": batch.ids["new"], "action_id": action["id"]}] and action["kind"] == "process"
    assert batch.commit(preview, "new") == committed  # given again: nothing new
    for other in (("new", "also"), ()):  # another choice from a batch already committed, or all of it
        with pytest.raises(ValueError, match="BATCH_ALREADY_COMMITTED"):
            batch.commit(preview, *other)
    assert batch.preview("new")["papers"][0]["status"] == "running"  # asked, not taken by the desktop yet
    batch.ws.connections.pump()
    batch.ws.connections.pump()
    assert batch.submitted == [batch.ids["new"]] and len(batch.actions()) == 1
    # A new preview finds it under way; the same papers committed again start nothing.
    again = batch.preview("new")
    assert again["papers"][0]["status"] == "running"
    with pytest.raises(ValueError, match="BATCH_SELECTION_INVALID"):
        batch.commit(again, "new")


@pytest.mark.parametrize("second", ["new", "also"])
def test_simultaneous_commits_return_only_their_own_selection(batch, second, monkeypatch):
    preview = batch.preview("new", "also")
    original = batch.ws.connections.processing_plan
    readers = Barrier(2)

    def read_plan():
        plan = original()
        readers.wait(timeout=15)
        return plan

    monkeypatch.setattr(batch.ws.connections, "processing_plan", read_plan)

    def submit(name):
        try:
            return batch.commit(preview, name)
        except ValueError as error:
            return str(error)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(submit, ("new", second)))
    for name, reply in zip(("new", second), results):
        if isinstance(reply, dict):
            assert reply["source_ids"] == [batch.ids[name]]
    if second == "new":
        assert results[0] == results[1]
    else:
        assert results.count("BATCH_ALREADY_COMMITTED") == 1
    receipt = next(r for r in results if isinstance(r, dict))
    assert [(a["source_id"], a["id"]) for a in batch.actions()] == [(q["source_id"], q["action_id"]) for q in receipt["queued"]]


def test_a_failed_second_enqueue_rolls_back_the_first_and_the_batch_can_retry(batch):
    preview = batch.preview("new", "also")
    with batch.ws.store.tx() as db:
        db.execute("""CREATE TRIGGER refuse_second_action BEFORE INSERT ON objects
                      WHEN NEW.kind='connector_action' AND EXISTS(SELECT 1 FROM objects WHERE kind='connector_action')
                      BEGIN SELECT RAISE(ABORT, 'second action refused'); END""")
    with pytest.raises(sqlite3.IntegrityError, match="second action refused"):
        batch.commit(preview)
    assert batch.actions() == []
    assert batch.ws.store.get("connector_batch", preview["id"])["committed"] is None
    with batch.ws.store.tx() as db:
        db.execute("DROP TRIGGER refuse_second_action")
    receipt = batch.commit(preview)
    assert {q["source_id"] for q in receipt["queued"]} == {batch.ids["new"], batch.ids["also"]}
    assert {q["action_id"] for q in receipt["queued"]} == {a["id"] for a in batch.actions()}


def test_retry_recovers_an_action_an_older_batch_wrote_before_its_receipt(batch):
    from memorive.research.workspace.store import digest

    preview = batch.preview("new", "also")
    source = batch.ids["new"]
    request = "batch_" + digest([preview["id"], source])[:32]
    first = batch.ws.connections.queue(batch.connection, "process", source_id=source, request_id=request)
    with pytest.raises(ValueError, match="BATCH_ALREADY_COMMITTED"):
        batch.commit(preview, "also")
    assert len(batch.actions()) == 1
    receipt = batch.commit(preview, "also", "new")
    assert receipt["skipped"] == []
    assert receipt["queued"][1] == {"source_id": source, "action_id": first["id"]}
    assert {q["action_id"] for q in receipt["queued"]} == {a["id"] for a in batch.actions()}
    assert batch.commit(preview, "new", "also") == receipt


def test_a_commit_follows_the_plan_agreed_to(batch):
    preview = batch.preview("new")
    _node(batch.settings, "analysis")["enabled"] = True  # the whole chain from now on, with other models
    batch.revision += 1
    with pytest.raises(ValueError, match="BATCH_PLAN_CHANGED"):
        batch.commit(preview, "new")
    longer = batch.preview("new")
    assert longer["plan"]["kind"] == "card_with_analysis"
    assert {"step": "07_ANALYSIS", "where": None, "model": None} in longer["plan"]["steps"]  # no model is chosen for it yet
    assert longer["papers"][0]["status"] == "missing" and {"code": "MODEL_NOT_READY", "step": "07_ANALYSIS"} in longer["papers"][0]["missing"]
    assert batch.actions() == []


def test_a_batch_kept_before_its_cost_estimate_was_removed_still_commits(batch):
    preview = batch.preview("new")
    old = batch.ws.store.get("connector_batch", preview["id"])
    steps = [dict(s, price={"currency": "CNY", "unit_tokens": 1000000, "input_cache_hit": 0.2, "input_cache_miss": 2, "output": 8},
                  output_tokens=4096) if s["where"] == "api" else s for s in old["plan"]["steps"]]
    batch.ws.store.put("connector_batch", preview["id"], "default",
                       dict(old, plan=dict(old["plan"], steps=steps), cost={"at_most": {"CNY": 0.05}, "papers_unknown": 0}))
    committed = batch.commit(preview, "new")  # claimed by its stored hash; the old price fields are not part of the plan
    assert [q["source_id"] for q in committed["queued"]] == [batch.ids["new"]]


def test_a_paper_that_changed_since_the_preview_is_left_out(batch):
    preview = batch.preview("new")
    (batch.folder / "new.md").write_text("# Another text\n", encoding="utf-8")
    committed = batch.commit(preview, "new")
    assert committed["queued"] == [] and committed["skipped"] == [
        {"source_id": batch.ids["new"], "status": "missing", "missing": [{"code": "ORIGINAL_CHANGED"}]}]
    assert batch.actions() == []


def test_papers_of_another_connection_or_none_are_refused(batch, tmp_path):
    other_folder = tmp_path / "other"
    other_folder.mkdir()
    (other_folder / "x.md").write_text("# X\n", encoding="utf-8")
    other = batch.ws.connections.save("default", "Other", "folder", str(other_folder))["id"]
    brought = batch.ws.connections.preview(other, paths=["x.md"])
    batch.ws.connections.commit(brought["id"], brought["preview_hash"])
    [foreign] = [d["id"] for d in batch.ws.store.list("connector_document", "default") if d["connection_id"] == other]
    for source_ids, code in (([foreign], "DOCUMENT_SCOPE_MISMATCH"), ([], "SOURCE_IDS_INVALID"),
                             ([batch.ids["new"]] * 2, "SOURCE_IDS_INVALID")):
        with pytest.raises(ValueError, match=code):
            batch.ws.call("memo.connection_batch_preview", {"connection_id": batch.connection, "source_ids": source_ids}, desktop=True)
    batch.ws.connections.processing_plan = None  # outside the window
    with pytest.raises(ValueError, match="MEMO_DESKTOP_PROCESSOR_REQUIRED"):
        batch.preview("new")
