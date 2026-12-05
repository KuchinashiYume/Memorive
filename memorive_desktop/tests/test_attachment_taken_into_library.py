"""A file added to a research conversation taken into the library (research/workspace/library_intake.py): it goes
through the inbox's import and dispatch as a file chosen there, without being looked for again, and its task says
which attachment it came from. The attachment stays as it was; another attachment of the same file is not taken in
with it.

The research workspace, the inbox (reached through its service adapter, as the window reaches it), the staging of
the window and the document worker are the real ones; only the steps of the workflow are not run.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest

from memorive.desktop.api.inbox_files import InboxFilesMixin
from memorive.desktop.service.facade import ApplicationFacade
from memorive.documents.inbox import InboxController, InboxServiceAdapter
from memorive.documents.inbox.contracts import InboxError
from memorive.documents.library.product_controller import paper_row_id
from memorive.documents.workflow.contracts import Core_NODE_IDS, CoreExecutionResult
from memorive.documents.workflow.worker import CoreVerticalWorker, CoreWorkerInterrupted
from memorive.platform.jobs.sandbox_store import SandboxJobStore
from memorive.research.workspace.library_intake import LibraryIntake
from memorive.research.workspace.service import ResearchWorkspace

NOTE = "\n".join(f"{n:03d} Growth of strain K12 doubled between 25 C and 37 C." for n in range(1, 31)).encode("utf-8")
OTHER = b"A second paper on the repainted laboratory.\n"


class Desk:
    """The workspace and the inbox of one desktop; the models of the workflow are set or not (ready)."""

    def __init__(self, root: Path):
        self.root, self.ready, self.added = root, True, 0
        self.ws = ResearchWorkspace(root / "workspace", catalog=lambda: [])
        self.staging = root / "staged"
        self.staging.mkdir()
        self.window = InboxFilesMixin()
        self.window._inbox_source_root = self.staging
        self.inbox = InboxController(source_roots=[self.staging], data_root=root / "inbox", include_sample_projection=False)
        self.inbox.workflow_snapshot_provider = self.settings
        self.service = InboxServiceAdapter(self.inbox)
        self.facade = ApplicationFacade(SandboxJobStore(root / "jobs", owner_id="taken-into-library"))
        self.worker = CoreVerticalWorker(facade=self.facade, inbox=self.inbox, profile_root=root / "profile",
                                         workflow_snapshot_provider=self.settings, executor=self)
        self.ws.library_intake = LibraryIntake(self.ws, desktop_call=self.service.call,
                                               stage_inbox_paths=self.window.stage_inbox_paths,
                                               job_state=lambda job_id: self.facade.get_job(job_id)["control_state"])

    def settings(self, plan=None):
        return {"configuration_ready": self.ready, "settings_sha256": "A" * 64, "workflow_config": {},
                "workflow_definition": {"nodes": [{"node_id": node} for node in Core_NODE_IDS]}}

    def execute(self, context, *, completed_node_ids, on_node_completed):
        for done, node in enumerate(Core_NODE_IDS, 1):
            on_node_completed(node, done)
        return CoreExecutionResult(artifacts=())

    def file(self, name, data):
        self.added += 1
        folder = self.root / "files" / str(self.added)
        folder.mkdir(parents=True)
        (folder / name).write_bytes(data)
        return folder / name

    def attach(self, thread, name, data):
        job = self.ws.attachments.attach(thread["id"], [str(self.file(name, data))])
        for future in list(self.ws.futures.values()):
            future.result(timeout=60)
        [item] = self.ws.attachments.status(job["id"])["items"]
        return self.ws.store.get("artifact", item["id"])

    def promote(self, artifact_id):
        return self.ws.call("memo.attachment_promote", {"project": "default", "artifact_id": artifact_id}, desktop=True)

    def status(self, artifact_id):
        return self.ws.call("memo.attachment_promotion", {"project": "default", "artifact_id": artifact_id}, desktop=True)


@pytest.fixture
def desk(tmp_path):
    made = Desk(tmp_path)
    yield made
    made.ws.close()


def sha256(data):
    return hashlib.sha256(data).hexdigest().upper()


def test_an_attachment_taken_in_is_processed_as_a_paper_whose_task_says_where_it_came_from(desk):
    thread = desk.ws.thread_create(temporary=True)
    artifact = desk.attach(thread, "Growth of K12.md", NOTE)
    status = desk.promote(artifact["id"])
    assert (status["status"], status["text_ready"], status["reason"]) == ("PROCESSING", True, None)

    item = desk.inbox.item_detail(status["item_id"])
    ref = {"kind": "research_attachment", "attachment_id": artifact["id"], "project": "default", "sha256": sha256(NOTE)}
    assert (item["name"], item["content_sha256"], item["promoted_from"]) == ("Growth of K12.md", sha256(NOTE), ref)
    assert list(desk.staging.iterdir()) == []  # the staged copy goes once the inbox has its own
    desk.worker.run_pending_once()
    job = desk.facade.get_job(desk.inbox.item_detail(status["item_id"])["job_id"])
    assert job["snapshots"]["resolved_task_input"]["content"]["promoted_from"] == ref
    done = desk.status(artifact["id"])
    assert (job["control_state"], done["status"]) == ("SUCCEEDED", "CARD_READY")
    # The page opens the paper by the library's row of its file.
    assert done["library_locator"] == "memorive://artifact/" + paper_row_id(sha256(NOTE))

    # The attachment stays in its conversation, temporary as before.
    after = desk.ws.store.get("artifact", artifact["id"])
    assert (after["state"], after["temporary_thread"]) == ("active", thread["id"])
    assert artifact["id"] in desk.ws.store.get("thread", thread["id"])["artifact_ids"]
    # Taken in again: the same paper, neither imported nor started a second time.
    assert desk.promote(artifact["id"])["item_id"] == status["item_id"]
    assert len(desk.inbox.store.list_items()) == len(desk.inbox.store.list_intents()) == 1


def test_without_a_model_for_its_steps_the_paper_waits_and_the_attachment_can_still_be_read(desk):
    desk.ready = False
    artifact = desk.attach(desk.ws.thread_create(), "notes.md", NOTE)
    status = desk.promote(artifact["id"])
    assert (status["status"], status["reason"], status["text_ready"], status["library_locator"]) == (
        "CARD_NOT_MADE", "INBOX_WORKFLOW_NOT_READY", True, None)
    assert desk.inbox.item_detail(status["item_id"])["state"] == "QUEUED"
    assert desk.inbox.store.list_intents() == []
    preview = desk.ws.call("memo.material_preview", {"project": "default", "artifact_id": artifact["id"]}, desktop=True)
    assert "Growth of strain K12" in preview["evidence"][0]["text"]

    # Reading what became of it starts nothing, also once the models are set; taking it in again starts it.
    desk.ready = True
    assert desk.status(artifact["id"])["status"] == "CARD_NOT_MADE"
    assert desk.inbox.store.list_intents() == []
    assert desk.promote(artifact["id"])["status"] == "PROCESSING"
    assert [intent["item_id"] for intent in desk.inbox.store.list_intents()] == [status["item_id"]]


def test_one_file_is_one_paper_and_an_attachment_of_the_same_file_is_not_taken_in_with_another(desk):
    first, second = desk.ws.thread_create(temporary=True), desk.ws.thread_create(temporary=True)
    a, b = desk.attach(first, "paper.md", NOTE), desk.attach(second, "paper.md", NOTE)
    assert a["id"] != b["id"]
    taken = desk.promote(a["id"])
    assert desk.status(b["id"])["status"] == "NOT_TAKEN_IN"
    assert desk.ws.store.get("artifact", b["id"])["temporary_thread"] == second["id"]
    assert desk.promote(b["id"])["item_id"] == taken["item_id"]

    # A file put in the library from the inbox before: the attachment of the same file finds that paper.
    staged = desk.window.stage_inbox_paths([str(desk.file("other.md", OTHER))])
    [imported] = desk.inbox.import_paths(staged["paths"], request_id="from-the-inbox")["items"]
    found = desk.promote(desk.attach(first, "other copy.md", OTHER)["id"])
    assert found["item_id"] == imported["item"]["item_id"]
    live = [item for item in desk.inbox.store.list_items() if item["state"] != "DEDUPLICATED"]
    assert sorted(item["content_sha256"] for item in live) == sorted([sha256(NOTE), sha256(OTHER)])


def test_a_task_cancelled_on_the_task_page_is_said_cancelled_and_taking_it_in_again_does_not_restart_it(
        desk, monkeypatch):
    artifact = desk.attach(desk.ws.thread_create(), "notes.md", NOTE)
    status = desk.promote(artifact["id"])

    def stopped(_item):
        raise CoreWorkerInterrupted("stopped once its task was made")

    with monkeypatch.context() as patch:
        patch.setattr(desk.worker, "source_path", stopped)
        with pytest.raises(CoreWorkerInterrupted):
            desk.worker.run_pending_once()
    job_id = desk.inbox.store.read_item(status["item_id"])["job_id"]
    desk.facade.cancel_job(job_id, expected_version=desk.facade.get_job(job_id)["version"], idempotency_key="cancel")
    assert desk.worker.run_pending_once()["status"] == "CANCELLED"

    assert desk.status(artifact["id"])["status"] == "CANCELLED"
    again = desk.promote(artifact["id"])  # the same paper; it starts again from the task page
    assert (again["status"], again["item_id"], again["job_id"]) == ("CANCELLED", status["item_id"], job_id)
    assert len(desk.inbox.store.list_intents()) == 1


def test_a_paper_taken_out_of_the_inbox_can_be_taken_in_again(desk):
    desk.ready = False  # it waits in the inbox, where it can be taken out
    artifact = desk.attach(desk.ws.thread_create(), "notes.md", NOTE)
    first = desk.promote(artifact["id"])
    desk.inbox.soft_delete([first["item_id"]], operation_id="take-out")
    assert desk.status(artifact["id"])["status"] == "REMOVED"
    again = desk.promote(artifact["id"])
    assert again["item_id"] != first["item_id"] and again["status"] == "CARD_NOT_MADE"
    assert desk.inbox.item_detail(again["item_id"])["content_sha256"] == sha256(NOTE)


def test_an_import_whose_answer_was_lost_is_found_again_and_not_made_twice(desk):
    artifact = desk.attach(desk.ws.thread_create(), "notes.md", NOTE)
    lost = []

    def answer_lost(method, params):
        result = desk.service.call(method, params)
        if method == "inbox.import_paths" and not lost:
            lost.append(params["request_id"])
            raise ConnectionError("the service stopped before it answered")
        return result

    desk.ws.library_intake.call = answer_lost
    with pytest.raises(ConnectionError):
        desk.promote(artifact["id"])
    status = desk.promote(artifact["id"])
    assert status["status"] == "PROCESSING"
    assert [item["item_id"] for item in desk.inbox.store.list_items()] == [status["item_id"]]


def test_a_file_changed_while_it_is_copied_for_the_inbox_is_refused_and_its_copy_does_not_stay(desk):
    artifact = desk.attach(desk.ws.thread_create(), "notes.md", NOTE)
    stage, kept = desk.ws.library_intake.stage, []

    def changed_meanwhile(paths, **kwargs):
        kept.append(Path(paths[0]))
        kept[0].write_bytes(OTHER)  # the conversation's copy changes just before it is copied
        return stage(paths, **kwargs)
    desk.ws.library_intake.stage = changed_meanwhile
    with pytest.raises(ValueError, match="ATTACHMENT_SNAPSHOT_CONFLICT"):
        desk.promote(artifact["id"])
    assert desk.inbox.store.list_items() == [] and list(desk.staging.iterdir()) == []
    assert desk.status(artifact["id"])["status"] == "NOT_TAKEN_IN"

    # The file as it was added: taken in, and its record and the inbox item name the same bytes.
    desk.ws.library_intake.stage = stage
    kept[0].write_bytes(NOTE)
    item = desk.inbox.item_detail(desk.promote(artifact["id"])["item_id"])
    assert item["content_sha256"] == item["promoted_from"]["sha256"] == sha256(NOTE)
    assert desk.ws.store.get("library_intake", artifact["id"])["sha256"] == sha256(NOTE)


def logged(folder):
    path = folder / "log.txt"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def test_a_copy_that_cannot_be_taken_away_after_the_import_is_logged_and_the_paper_stays_taken_in(
        desk, monkeypatch, tmp_path):
    monkeypatch.setenv("MEMORIVE_RUNTIME_LOG_LOG_DIR", str(tmp_path / "log"))
    artifact = desk.attach(desk.ws.thread_create(), "notes.md", NOTE)
    remove = os.remove

    def held(path):  # another program has the staged copy open
        if Path(path).parent.name.startswith("stage_"):
            raise PermissionError(13, "in use", str(path))
        remove(path)
    with monkeypatch.context() as patch:
        patch.setattr(os, "remove", held)
        status = desk.promote(artifact["id"])
    assert status["status"] == "PROCESSING"
    assert [path.name for folder in desk.staging.iterdir() for path in folder.iterdir()] == ["notes.md"]
    [entry] = [e for e in logged(tmp_path / "log") if (e.get("context") or {}).get("step") == "clear_staged"]
    assert entry["context"] == {"step": "clear_staged", "error": "OSError, PermissionError",  # the copy, then its folder
                                "attachment_id": artifact["id"]}
    [folder] = desk.staging.iterdir()
    assert not {"notes.md", folder.name} & set(json.dumps(entry, ensure_ascii=False).replace('"', " ").split())
    # Taken in again: the same paper, not started a second time.
    assert desk.promote(artifact["id"])["item_id"] == status["item_id"]
    assert len(desk.inbox.store.list_intents()) == 1


def test_a_copy_already_gone_when_a_stopped_taking_in_is_done_again_is_no_failure(desk, monkeypatch, tmp_path):
    monkeypatch.setenv("MEMORIVE_RUNTIME_LOG_LOG_DIR", str(tmp_path / "log"))
    artifact = desk.attach(desk.ws.thread_create(), "notes.md", NOTE)
    store, put = desk.ws.store, desk.ws.store.put

    def stopped(kind, key, project, value, **kwargs):  # the app stops after the import, before it notes the paper
        if kind == "library_intake" and value.get("item_id"):
            raise ConnectionError("stopped")
        return put(kind, key, project, value, **kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(store, "put", stopped)
        with pytest.raises(ConnectionError):
            desk.promote(artifact["id"])
    assert list(desk.staging.iterdir()) == []
    assert desk.promote(artifact["id"])["status"] == "PROCESSING"
    assert len(desk.inbox.store.list_items()) == 1
    assert [e for e in logged(tmp_path / "log") if (e.get("context") or {}).get("step") == "clear_staged"] == []


def test_a_source_package_an_agent_converted_is_taken_in_by_the_file_it_was_made_from(desk, tmp_path):
    folder = tmp_path / "prepared"
    folder.mkdir()
    original, raw = b"The original the agent read.\n", b"# What the agent made of it\n"
    specs = {}
    for role, name, data in (("original", "source.txt", original), ("raw", "source.md", raw)):
        (folder / name).write_bytes(data)
        specs[role] = {"path": name, "sha256": hashlib.sha256(data).hexdigest()}
    (folder / "bundle.json").write_text(json.dumps({
        "schema": "memo-source/1", **specs, "source_sha256": specs["original"]["sha256"], "converter": {"name": "offline"},
        "warnings": [], "pages": [{"page": None, "line_start": 1, "line_end": 1}]}), encoding="utf-8")
    row = desk.ws.skill.import_source(desk.ws.thread_create()["id"], folder / "bundle.json")

    item = desk.inbox.item_detail(desk.promote(row["id"])["item_id"])
    assert (item["name"], item["content_sha256"]) == ("source.txt", sha256(original))


def test_only_a_file_added_to_a_conversation_is_taken_in_and_only_by_the_window(desk):
    artifact = desk.attach(desk.ws.thread_create(), "notes.md", NOTE)
    paper = {key: value for key, value in artifact.items() if key not in {"id", "revision"}}
    desk.ws.store.put("artifact", "art_library_paper", "default", dict(paper, kind="library"))
    with pytest.raises(ValueError, match="MATERIAL_NOT_AN_ATTACHMENT"):
        desk.promote("art_library_paper")
    picture = desk.attach(desk.ws.thread_create(), "figure.webp", b"RIFF....WEBP")  # the inbox takes no webp
    with pytest.raises(ValueError, match="IMPORT_FORMAT_UNSUPPORTED"):
        desk.promote(picture["id"])
    with pytest.raises(ValueError, match="METHOD_NOT_ALLOWED"):  # an external agent
        desk.ws.call("memo.attachment_promote", {"project": "default", "artifact_id": artifact["id"]})
    desk.ws.library_intake = None  # a workspace the window did not bind
    with pytest.raises(ValueError, match="LIBRARY_INTAKE_UNAVAILABLE"):
        desk.promote(artifact["id"])
    assert desk.inbox.store.list_items() == [] and list(desk.staging.iterdir()) == []


def test_the_inbox_takes_where_a_file_was_promoted_from_only_in_its_own_form(desk):
    staged = desk.window.stage_inbox_paths([str(desk.file("notes.md", NOTE))])
    good = {"kind": "research_attachment", "attachment_id": "art_1", "project": "default"}
    for wrong in (dict(good, sha256=sha256(OTHER)), dict(good, kind="note"), dict(good, project=""), "art_1"):
        with pytest.raises(InboxError, match="INBOX_PROMOTED_FROM_INVALID"):
            desk.service.call("inbox.import_paths", {"paths": staged["paths"], "request_id": "with-a-reference",
                                                     "promoted_from": [wrong]})
    assert desk.inbox.store.list_items() == []


def test_a_copy_is_staged_under_the_name_given_and_a_name_that_leaves_its_folder_is_refused(tmp_path):
    window = InboxFilesMixin()
    window._inbox_source_root = tmp_path / "staged"
    window._inbox_source_root.mkdir()
    kept = tmp_path / ("0" * 64 + ".pdf")  # a research attachment is kept under its sha256
    kept.write_bytes(b"%PDF-1.4 synthetic")
    receipt = window.stage_inbox_paths([str(kept)], names=["Growth of K12.pdf"])
    assert Path(receipt["paths"][0]).name == "Growth of K12.pdf"
    assert Path(receipt["paths"][0]).read_bytes() == kept.read_bytes()
    for name in ("../outside.pdf", "..", "inner/paper.pdf", "C:paper.pdf", "paper.txt", "", "Chapter 1: Methods.pdf",
                 "why?.pdf", "tab\there.pdf"):
        with pytest.raises(ValueError, match="INBOX_STAGE_NAME_INVALID"):
            window.stage_inbox_paths([str(kept)], names=[name])
    assert len(list(window._inbox_source_root.iterdir())) == 1  # a refused name makes no folder
