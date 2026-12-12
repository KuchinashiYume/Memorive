"""A paper's processing read back after an answer or the desktop was lost (research/workspace/task_progress.py,
desktop_connections.py, documents/workflow/outcome.py): a request is found again by its request id, each paper says
where it is and what may come next, a desktop that stopped while handing papers on reads back what it did, and a card
saved whose registration failed is registered again without a model. The papers are those of batch processing
(test_batch_processing.py); the inbox, the main line's tasks and the library are stand-ins.
"""
from __future__ import annotations

import json
import time
from types import SimpleNamespace

import pytest

from memorive.documents.library.card_versions import FOLDER, card_version_id
from memorive.documents.workflow.contracts import ANALYSIS_FOR_CARD, PLAN_VERSIONS, TOPOLOGIES
from memorive.documents.workflow.outcome import job_outcome, task_outcome
from memorive.research.workspace import desktop_connections, task_progress
from memorive.research.workspace.service import ResearchWorkspace
from memorive.research.workspace.store import digest
from test_batch_processing import PAPERS


class Inbox:
    """The inbox as the desktop calls it: an import and a dispatch are taken once by their keys."""

    def __init__(self):
        self.items, self.imports, self.dispatches = {}, 0, 0

    def __call__(self, method, params):
        if method == "inbox.import_paths":
            key = params["request_id"]
            if key not in self.items:
                self.imports += 1
                self.items[key] = {"item_id": "item_" + key, "job_id": None, "state": "QUEUED"}
            return {"items": [{"item": dict(self.items[key])}]}
        item = next(i for i in self.items.values() if i["item_id"] == params["item_id"])
        if method == "inbox.dispatch":
            if not item["job_id"]:
                self.dispatches += 1
                item.update(job_id="job_" + item["item_id"][-12:], state="HANDED_OFF")
            return {"intent": {}}
        return dict(item)  # inbox.item_detail


class Desk:
    def __init__(self, root, monkeypatch):
        monkeypatch.setattr(desktop_connections, "FOLLOW_SECONDS", .05)
        monkeypatch.setattr(desktop_connections, "FINISHED_SECONDS", .2)
        monkeypatch.setattr(desktop_connections, "job_results", lambda library, job: [])
        self.root = root
        self.ws = ResearchWorkspace(root / "workspace", catalog=lambda: [])
        folder = root / "papers"
        folder.mkdir()
        for name, title in PAPERS.items():
            (folder / f"{name}.md").write_text(f"# {title}\n\n" + "It doubled at 37 C. " * 40, encoding="utf-8")
        self.connection = self.ws.connections.save("default", "Papers", "folder", str(folder))["id"]
        brought = self.ws.connections.preview(self.connection, paths=[f"{name}.md" for name in PAPERS])
        self.ws.connections.commit(brought["id"], brought["preview_hash"])
        self.ids = {d["title"]: d["id"] for d in self.ws.store.list("connector_document", "default")}
        self.ws.developer.save_automation({"enabled": True, "max_queued": 20}, 0)
        self.agent, self.other = (self.ws.developer.save({"name": name, "enabled": True, "projects": ["default"],
                                                          "connection_ids": [self.connection],
                                                          "scopes": ["read", "automation", "model"]})["id"]
                                  for name in ("Agent", "Another agent"))
        self.inbox, self.control, self.outcome, self.registered = Inbox(), {}, {}, 0

    def submit(self, client, name, request, kind="process"):
        return self.ws.developer.call(client, "memo.job_submit", {"connection_id": self.connection, "kind": kind,
                                                                  "source_id": self.ids[name], "request_id": request})

    def lookup(self, client, request):
        return self.ws.developer.call(client, "memo.job_lookup", {"request_id": request})

    def status(self, client, job):
        return self.ws.developer.call(client, "memo.job_status", {"job_id": job["id"]})

    def actions(self):
        return {a["source_id"]: a for a in self.ws.store.list("connector_action", "default")}

    def withdraw(self, client, scope=None, connection=None):
        saved = self.ws.developer.client(client)
        self.ws.developer.save({k: saved[k] for k in ("name", "enabled", "projects")}
                               | {"scopes": [s for s in saved["scopes"] if s != scope],
                                  "connection_ids": [i for i in saved["connection_ids"] if i != connection]},
                               client, saved["revision"])

    def stage_paths(self, paths):
        staged = self.root / "staged"
        staged.mkdir(exist_ok=True)
        copies = []
        for path in paths:
            copy = staged / ("copy_" + str(len(list(staged.iterdir()))) + ".md")
            copy.write_bytes(open(path, "rb").read())
            copies.append(str(copy))
        return {"paths": copies}

    def start(self):
        desk = self

        class Service:
            def call(self, method, params):
                return {"control_state": desk.control.get(params["job_id"])}

        class Library:
            def refresh_core_products(self):
                pass

            def remember_bibliography(self, sha256, document):
                pass

            def register_card_versions(self):
                desk.registered += 1

        def inbox(method, params):
            answer = self.inbox(method, params)
            if method == "inbox.item_detail" and answer.get("job_id") in self.outcome:
                answer["outcome"] = self.outcome[answer["job_id"]]
            return answer

        desktop_connections.bind(self.ws, library=Library(), service=Service(), desktop_call=inbox,
                                 stage_inbox_paths=self.stage_paths)

    def stop(self):
        self.ws.connector_stop.set()
        if self.ws.connector_thread:
            self.ws.connector_thread.join(10)
        self.ws.store.put("connector_host", "desktop", "", {"heartbeat": 0})  # the window is closed

    def until(self, true, seconds=10):
        end = time.monotonic() + seconds
        while not true():
            assert time.monotonic() < end, "it did not happen"
            time.sleep(.02)


@pytest.fixture
def desk(tmp_path, monkeypatch):
    made = Desk(tmp_path, monkeypatch)
    yield made
    made.stop()
    made.ws.close()


def test_an_item_removed_from_the_inbox_does_not_hide_service_failures(desk, tmp_path):
    from memorive.desktop.service.client import RemoteCallError
    from memorive.desktop.service.service import _safe_error
    from memorive.documents.inbox import InboxController
    from memorive.documents.inbox.contracts import InboxError

    inbox = InboxController(source_roots=[tmp_path], data_root=tmp_path / "inbox", include_sample_projection=False)
    with pytest.raises(InboxError) as missing:
        inbox.item_detail("absent")
    path = tmp_path / "article.md"
    path.write_text("# Trial\n\n" + "Participants were interviewed. " * 20, encoding="utf-8")
    item = inbox.import_paths([path], request_id="import-one")["items"][0]["item"]["item_id"]
    inbox.soft_delete([item], operation_id="remove-one")
    with pytest.raises(InboxError) as trashed:
        inbox.item_detail(item)

    def remote(method, params):
        raise RemoteCallError({"code": code})

    desk.inbox = remote
    desk.ws.connector_stop.set()
    desk.start()
    desk.ws.connector_thread.join(3)
    document = {"processing": {"item_id": item}}
    for gone in (missing, trashed):
        code = _safe_error(gone.value)[0]
        assert code == gone.value.code
        assert desk.ws.connections.processing_status(document) is None
    code = "INTERNAL_UNCLASSIFIED"
    with pytest.raises(RemoteCallError):
        desk.ws.connections.processing_status(document)


def test_a_lost_answer_is_read_back_by_its_request_id(desk):
    sent = desk.submit(desk.agent, "new", "paper-new-0001")
    asked = desk.lookup(desk.agent, "paper-new-0001")
    assert asked["outcome"] == "accepted" and asked["job"]["id"] == sent["id"]
    # No desktop has taken it: it waits for one, and may still be cancelled.
    assert (asked["job"]["stage"], asked["job"]["waits_for"]) == ("waiting_for_desktop", "desktop")
    assert asked["job"]["next"] == [{"method": "memo.job_cancel", "arguments": {"job_id": sent["id"]}}]
    desk.withdraw(desk.agent, "automation")
    with pytest.raises(ValueError, match="CLIENT_SCOPE_DENIED:automation"):
        desk.submit(desk.agent, "also", "paper-also-0001")
    refused = desk.lookup(desk.agent, "paper-also-0001")
    assert (refused["outcome"], refused["code"]) == ("refused", "CLIENT_SCOPE_DENIED:automation")
    assert desk.lookup(desk.agent, "never-sent-0001")["outcome"] == "unknown"
    # Another client's request of the same id is not this one's.
    assert desk.lookup(desk.other, "paper-new-0001")["outcome"] == "unknown"
    assert list(desk.actions()) == [desk.ids["new"]]  # looking up queued nothing


def test_a_request_is_not_read_back_once_its_connection_is_withdrawn(desk):
    sent = desk.submit(desk.agent, "new", "paper-new-0001")
    desk.withdraw(desk.agent, connection=desk.connection)
    # memo.job_lookup refuses what memo.job_status refuses: nothing of a withdrawn connection is read back by it.
    for read in (lambda: desk.status(desk.agent, sent), lambda: desk.lookup(desk.agent, "paper-new-0001")):
        with pytest.raises(ValueError, match="CLIENT_CONNECTION_DENIED"):
            read()


@pytest.mark.parametrize("kind, status, online, stage, waits, after", [
    ("ask", "QUEUED", True, "queued", None, ["memo.job_cancel"]),
    ("ask", "QUEUED", False, "waiting_for_desktop", "desktop", ["memo.job_cancel"]),
    ("ask", "INTERRUPTED", True, "interrupted", "person", []),
    ("process", "RECOVERY_REQUIRED", True, "interrupted", "person", []),
    ("process", "BLOCKED_BEFORE_START", True, "not_started", "person", ["memo.job_submit"]),
    ("process", "PAUSE_REQUESTED", True, "paused", "person", []),
    ("process", "RECOVERING", False, "waiting_for_desktop", "desktop", []),
])
def test_each_state_of_a_question_or_task_has_its_stage(kind, status, online, stage, waits, after):
    """A question by its research job's status, a paper the main line took by its task's control state."""
    ws = SimpleNamespace(connections=SimpleNamespace(desktop_online=lambda: online))
    action = {"id": "action_1", "kind": kind, "status": "DISPATCHED", "connection_id": "c1", "source_id": "s1"}
    value = {"status": status} if kind == "ask" else {"status": "DISPATCHED", "processing": {"control_state": status}}
    placed = task_progress.place(ws, action, value)
    assert (placed["stage"], placed["waits_for"], [n["method"] for n in placed["next"]]) == (stage, waits, after)


def test_agent_process_finishes_when_its_card_can_be_read_in_the_project():
    ws = SimpleNamespace(connections=SimpleNamespace(desktop_online=lambda: True))
    action = {"id": "job", "kind": "process", "status": "DISPATCHED", "connection_id": "c",
              "source_id": "s", "project": "p"}
    processing = {"control_state": "SUCCEEDED", "card_analysis_refs": {"card_ref": {}},
                  "include_card_in_project": True}
    def status():
        return task_progress.place(ws, action, {"status": "COMPLETE", "processing": processing})

    waiting = status()
    assert (waiting["status"], waiting["stage"]) == ("RUNNING", "card_saved_registration_pending")
    assert waiting["next"][-1] == {"method": "memo.job_status", "arguments": {"job_id": "job"}}
    del processing["include_card_in_project"]
    processing["project_card"] = {"paper_id": "paper", "card_version_id": "version"}
    done = status()
    assert done["stage"] == "done"
    assert done["next"][-1] == {"method": "memo.card_entries", "arguments": {"project": "p", **processing["project_card"]}}


@pytest.mark.parametrize("item, job, original_job, live", [
    ("old", "first", None, True), ("old", "first", "first", True),
    ("old", "replacement", "first", False), ("new", "replacement", None, False),
])
def test_process_status_only_follows_the_task_originally_started(desk, item, job, original_job, live):
    request = "original-process-01"
    sent = desk.submit(desk.agent, "new", request)
    store = desk.ws.store
    action = store.get("connector_action", sent["id"])
    original = {"item_id": "old", "job_id": original_job, "state": "QUEUED"}
    store.put("connector_action", sent["id"], "default", dict(action, status="DISPATCHED", result=original))
    doc = store.get("connector_document", desk.ids["new"])
    current = {"item_id": item, "job_id": job, "control_state": "SUCCEEDED"}
    store.put("connector_document", doc["id"], "default", dict(doc, processing=current))
    for status in (desk.status(desk.agent, sent), desk.lookup(desk.agent, request)["job"],
                   desk.submit(desk.agent, "new", request)):
        assert status["processing"] == (current if live else original)
        if live:
            assert status["status"] == "COMPLETE"
        else:
            assert status["status"] == "UNAVAILABLE" and status["next"] == []


def test_a_desktop_that_stopped_while_handing_on_reads_back_what_it_did(desk):
    first, second = desk.submit(desk.agent, "new", "paper-new-0001"), desk.submit(desk.agent, "also", "paper-also-0001")
    # The desktop took the first paper, the inbox imported and started it, and the desktop stopped before it kept that.
    document = desk.ws.store.get("connector_document", desk.ids["new"])
    key = "stage_" + digest([document["document_id"], document["file_hash"]])[:28]
    desk.ws.store.put("connector_stage", key, "default", desk.stage_paths([document["path"]]))
    desk.inbox.items[key] = {"item_id": "item_" + key, "job_id": "job_before", "state": "HANDED_OFF"}
    desk.ws.store.put("connector_action", first["id"], "default", dict(desk.actions()[desk.ids["new"]], status="RUNNING"))
    desk.control["job_before"] = "RUNNING"
    desk.start()
    desk.until(lambda: all(a["status"] == "DISPATCHED" for a in desk.actions().values()))
    # The first paper is followed as the task the inbox started; only the second was imported and started now.
    assert (desk.inbox.imports, desk.inbox.dispatches) == (1, 1)
    desk.until(lambda: desk.status(desk.agent, first)["stage"] == "running")
    assert desk.status(desk.agent, first)["processing"]["job_id"] == "job_before" and desk.actions()[desk.ids["new"]]["resumed_at"]
    # The desktop is closed: both papers wait for it.
    desk.stop()
    assert [desk.status(desk.agent, job)["stage"] for job in (first, second)] == ["waiting_for_desktop"] * 2


def test_each_paper_says_where_it_is_and_the_others_go_on(desk):
    jobs = {name: desk.submit(desk.other, name, f"paper-{name}-0001") for name in ("new", "also", "done")}
    withdrawn = desk.submit(desk.agent, "scan", "paper-scan-0001")
    desk.withdraw(desk.agent, "automation")  # before the desktop took it
    desk.start()
    desk.until(lambda: all(a["status"] in {"DISPATCHED", "ERROR"} for a in desk.actions().values()))
    taken = {name: desk.ws.store.get("connector_document", desk.ids[name])["processing"]["item_id"] for name in jobs}
    job = {name: next(i["job_id"] for i in desk.inbox.items.values() if i["item_id"] == taken[name]) for name in jobs}
    card_ref = {"source_sha256": "A" * 64, "job_id": job["done"], "artifact_id": "core-card", "sha256": "B" * 64}
    desk.control.update({job["new"]: "FAILED", job["also"]: "RUNNING", job["done"]: "SUCCEEDED"})
    desk.outcome.update({job["new"]: {"failed_node_id": "03_CARD_DISTILL", "reason_code": "MODEL_TIMEOUT"},
                         job["done"]: {"entry_registration": {"state": "PENDING_RECOVERY", "card_ref": card_ref}}})
    stages = {"new": "failed", "also": "running", "done": "card_saved_registration_pending"}
    desk.until(lambda: all(desk.status(desk.other, jobs[name])["stage"] == stage for name, stage in stages.items()))
    seen = {name: desk.status(desk.other, j) for name, j in jobs.items()}
    assert seen["new"]["stage"] == "failed" and (seen["new"]["step"], seen["new"]["reason"]) == ("03_CARD_DISTILL", "MODEL_TIMEOUT")
    assert seen["new"]["next"][0]["arguments"] == {"connection_id": desk.connection, "kind": "process_retry",
                                                   "source_id": desk.ids["new"]}
    assert seen["also"]["stage"] == "running" and seen["done"]["waits_for"] == "desktop"
    refused = desk.status(desk.agent, withdrawn)
    assert (refused["stage"], refused["waits_for"]) == ("refused_at_start", "person")
    # The saved card is registered again, once, and nothing is started for it.
    desk.until(lambda: desk.registered == 1)
    time.sleep(.5)
    assert desk.registered == 1 and (desk.inbox.imports, desk.inbox.dispatches) == (3, 3)
    desk.outcome[job["done"]] = {"entry_registration": {"state": "REGISTERED"}}
    desk.until(lambda: desk.status(desk.other, jobs["done"])["stage"] == "done")


def test_a_task_says_whether_its_saved_card_is_registered(tmp_path):
    card_ref = {"source_sha256": "A" * 64, "job_id": "job1", "artifact_id": "core-card", "sha256": "B" * 64}
    folder = tmp_path / "jobs" / "job1"
    folder.mkdir(parents=True)
    (folder / "worker_terminal_receipt.json").write_text(json.dumps({
        "status": "SUCCEEDED", "entry_registration": "pending_recovery",
        "entry_registration_retry": {"reason_code": "OSError", "card_ref": card_ref, "retried_by": "library.refresh"}}))
    job = {"job_id": "job1", "control_state": "SUCCEEDED"}
    assert task_outcome(job, folder)["entry_registration"]["state"] == "PENDING_RECOVERY"
    assert job_outcome(job, places_in(tmp_path), look_for_files=False)["entry_registration"]["state"] == "PENDING_RECOVERY"
    # A refresh of the library registered it since.
    paper = tmp_path / "library" / FOLDER / ("a" * 64)
    paper.mkdir(parents=True)
    (paper / "paper.json").write_text(json.dumps({"source_sha256": "a" * 64, "versions": [
        {"card_version_id": card_version_id(card_ref)}]}))
    assert job_outcome(job, places_in(tmp_path), look_for_files=False)["entry_registration"] == {
        "state": "REGISTERED", "reason_code": None, "card_ref": card_ref}
    assert task_outcome({"job_id": "job2", "control_state": "SUCCEEDED"}, tmp_path)["entry_registration"]["state"] is None


def test_an_analysis_of_a_card_is_registered_once_that_card_holds_it(tmp_path):
    # The analysis names the card it was asked of, a version of its paper long before; its own record is what waits.
    card_ref = {"source_sha256": "A" * 64, "job_id": "job0", "artifact_id": "core-card", "sha256": "B" * 64}
    analysis = {"job_id": "job1", "analysis": "07_ANALYSIS"}
    folder = tmp_path / "jobs" / "job1"
    folder.mkdir(parents=True)
    (folder / "worker_result.json").write_text(json.dumps({"metrics": {
        "plan_kind": ANALYSIS_FOR_CARD, "card_ref": card_ref, "analysis_versions": [analysis]}}))
    (folder / "worker_terminal_receipt.json").write_text(json.dumps({
        "status": "SUCCEEDED", "entry_registration": "pending_recovery",
        "entry_registration_retry": {"reason_code": "OSError", "card_ref": card_ref, "retried_by": "library.refresh"}}))
    definition = {"processing_plan": {"version": PLAN_VERSIONS[ANALYSIS_FOR_CARD], "kind": ANALYSIS_FOR_CARD},
                  "nodes": [{"node_id": node} for node in TOPOLOGIES[ANALYSIS_FOR_CARD][0]]}
    job = {"job_id": "job1", "control_state": "SUCCEEDED", "snapshots": {"workflow_definition": {"content": definition}}}
    version = card_version_id(card_ref)
    paper = tmp_path / "library" / FOLDER / ("a" * 64)
    (paper / "v").mkdir(parents=True)
    (paper / "paper.json").write_text(json.dumps({"source_sha256": "a" * 64, "versions": [{"card_version_id": version}]}))
    record = {"card_version_id": version, "source_sha256": "a" * 64, "card_ref": card_ref, "entries": []}
    (paper / "v" / f"{version}.json").write_text(json.dumps(record))
    assert job_outcome(job, places_in(tmp_path), look_for_files=False)["entry_registration"]["state"] == "PENDING_RECOVERY"
    # A refresh of the library added it to that card's version.
    (paper / "v" / f"{version}.json").write_text(json.dumps(dict(record, analysis_versions=[analysis])))
    assert job_outcome(job, places_in(tmp_path), look_for_files=False)["entry_registration"]["state"] == "REGISTERED"


def places_in(root):
    """Where job_outcome reads a job's records and the library (platform/folders/places.py), under root."""
    return SimpleNamespace(library=root / "library", job=lambda job_id: root / "jobs" / job_id)
