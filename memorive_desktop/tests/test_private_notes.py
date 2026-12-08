"""The reader's own Zotero highlights, comments and notes as an Agent's client sees them (research/workspace/private_notes.py):
granted apart for one Zotero connection, and nothing of them without the grant. Made PDFs; the model is a stand-in, nothing
is sent.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from memorive.documents.library.product_controller import paper_row_id
from memorive.models.gateway.research_prompt_cache import decode_research_prompt
from memorive.research.workspace.evidence import library_artifact
from memorive.research.workspace.service import ResearchWorkspace
from memorive.research.workspace.store import digest
from tests.test_connected_questions import AGENT, CHAT
from tests.test_connected_sources import pdf

COMMENT = "这个通量可能被高估了，对照组没有说明。"
ANNOTATIONS = [{"id": "ANNO0001", "text": "permeate flux was 42 LMH", "comment": COMMENT, "page": 2},
               {"id": "ANNO0002", "text": "Coated hollow fibres", "comment": "", "page": 1}]
NOTE = "读后记：膜面积没有给出，需要问作者。"


class Desk:
    """Two projects, each with a Zotero library holding the same PDF, its highlights and comments, and a reading note."""

    def __init__(self, root):
        self.ws = ResearchWorkspace(root / "workspace", catalog=lambda: [])
        self.connections = self.ws.connections
        self.other = self.ws.project_save("Elsewhere")["id"]
        self.libraries, self.files = {}, {}
        for project in ("default", self.other):
            folder = root / ("Zotero-" + project)
            path = folder / "storage" / "PDF00001" / "coated.pdf"
            if self.files:
                path.parent.mkdir(parents=True)
                shutil.copyfile(next(iter(self.files.values())), path)
            else:
                pdf(path, "Coated hollow fibres were tested.", "The permeate flux was 42 LMH at 1 bar.")
            self.files[project] = path
            self.libraries[project] = self.connections.save(project, "Zotero", "zotero", str(folder))
            self.bring(project, self.paper(project), self.note())
        self.sha = digest(self.files["default"].read_bytes()).upper()

    def paper(self, project, **more):
        return {"item_key": "ITEM0001", "attachment_key": "PDF00001", "library_id": "1", "title": "Coated fibres",
                "source_key": "ITEM0001:PDF00001", "path": str(self.files[project]), "annotations": ANNOTATIONS, **more}

    @staticmethod
    def note(**more):
        return {"item_key": "ITEM0001", "note_key": "NOTE0001", "library_id": "1", "title": "Coated fibres · 读后记",
                "source_key": "ITEM0001:note:NOTE0001", "note": NOTE, **more}

    def bring(self, project, *items):
        preview = self.connections.preview(self.libraries[project]["id"], items=list(items))
        self.connections.commit(preview["id"], preview["preview_hash"])

    def update(self, project, *items):
        self.connections.update(self.libraries[project]["id"], items=list(items))

    def document(self, project, note=False):
        return next(d for d in self.ws.store.list("connector_document", project) if bool(d.get("note_key")) == note)

    def excerpt(self, project, part=":annotations"):
        """The id of an excerpt of the reader's own, as the desktop has it."""
        with self.ws.store.read() as db:
            return db.execute("SELECT id FROM chunks WHERE artifact_id=? ORDER BY line_start",
                              (library_artifact(project, self.document(project, part == ":note")["id"] + part),)).fetchone()[0]

    def client(self, grants=(), scopes=("read",), connections=(), agent=""):
        return self.ws.developer.save({"name": "Agent", "enabled": True, "agent": agent, "projects": ["*"], "connection_ids": list(connections),
                                       "scopes": list(scopes), "private_notes": [dict(g) for g in grants]})

    def grant(self, project, read=True, model=False):
        return {"connection_id": self.libraries[project]["id"], "read": read, "model": model}

    def call(self, client, method, **p):
        return self.ws.developer.call(client["id"], method, p)


@pytest.fixture
def desk(tmp_path):
    made = Desk(tmp_path)
    yield made
    made.ws.close()


def private(results):
    return [r for r in results if r.get("material") in {"annotation", "note"}]


def notes_of(desk, project):
    """The materials of a project's highlights and comments and of its reading note."""
    return {library_artifact(project, desk.document(project, note)["id"] + part) for note, part in ((False, ":annotations"), (True, ":note"))}


def told(desk, client):
    """The ids of everything the client's events name."""
    ids, cursor = set(), 0
    while True:
        page = desk.call(client, "memo.events", cursor=cursor, limit=200)
        ids |= {e["id"] for e in page["events"]}
        cursor = page["next_cursor"]
        if not page["has_more"]:
            return ids


# ① a comment in Chinese finds the English paper, and says what it is

def test_a_comment_finds_its_paper_and_says_it_is_a_comment(desk):
    client = desk.client([desk.grant("default")])
    found = desk.call(client, "memo.paper_notes", project="default", query="通量 高估")
    [paper] = found["papers"]
    assert (paper["title"], paper["source_sha256"], paper["paper_id"]) == ("Coated fibres", desk.sha, paper_row_id(desk.sha))
    [note] = paper["notes"]
    assert (note["kind"], note["hit"], note["comment"], note["state"]) == ("annotation", ["comment"], COMMENT, "current")
    assert note["open"] == "zotero://open-pdf/library/items/PDF00001?page=2&annotation=ANNO0001"
    read = desk.call(client, "memo.read_evidence", project="default", evidence_id=note["evidence_ids"][0], expected_hash=note["content_hash"])
    assert read["annotation"] == {"key": "ANNO0001", "highlight": "permeate flux was 42 LMH", "comment": COMMENT}
    [reading] = desk.call(client, "memo.paper_notes", project="default", query="膜面积")["papers"][0]["notes"]
    assert (reading["kind"], reading["hit"], reading["text"]) == ("note", ["note"], NOTE)
    assert reading["open"] == "zotero://select/library/items/NOTE0001"
    assert found["access"] == [{"connection_id": desk.libraries["default"]["id"], "name": "Zotero", "state": "granted", "model": False,
                                "online": True, "synced_at": found["access"][0]["synced_at"]}] and found["access"][0]["synced_at"]


def test_a_papers_notes_are_listed_by_the_paper_and_a_page_at_a_time(desk):
    client = desk.client([desk.grant("default")])
    first = desk.call(client, "memo.paper_notes", project="default", paper_id=paper_row_id(desk.sha), limit=2)
    assert [n["note_ref"].split("#")[1] for n in first["papers"][0]["notes"]] == ["note", "ANNO0002"] and first["next_cursor"]
    rest = desk.call(client, "memo.paper_notes", project="default", paper_id=paper_row_id(desk.sha), cursor=first["next_cursor"])
    assert [n["note_ref"].split("#")[1] for n in rest["papers"][0]["notes"]] == ["ANNO0001"] and rest["next_cursor"] is None
    with pytest.raises(ValueError, match="CURSOR_INVALID"):
        desk.call(client, "memo.paper_notes", project="default", cursor=first["next_cursor"])
    assert not first["papers"][0]["in_project_papers"]  # the project has the paper only through Zotero


def test_a_paper_search_says_how_many_notes_a_paper_has(desk):
    path = desk.files["default"]
    desk.ws.index.add_library_file("default", path=str(path), root=str(path.parent), external_id="library:coated", title="Coated fibres",
                                   expected_hash=desk.sha.lower(), material_layer="original", source_content_hash=desk.sha.lower())
    [paper] = desk.call(desk.client([desk.grant("default")]), "memo.paper_search", project="default", query="permeate flux")["papers"]
    assert paper["private_notes"] == 3
    assert {"method": "memo.paper_notes", "arguments": {"project": "default", "paper_id": paper["paper_id"]}} in paper["next"]
    assert "private_notes" not in desk.call(desk.client(), "memo.paper_search", project="default", query="permeate flux")["papers"][0]


# ① what was deleted, edited, withdrawn or is offline is told so

def test_an_edited_or_deleted_note_says_so(desk):
    client = desk.client([desk.grant("default")])
    listed = desk.call(client, "memo.paper_notes", project="default", paper_id=paper_row_id(desk.sha))["papers"][0]["notes"]
    seen = {n["note_ref"].split("#")[1]: n for n in listed}
    desk.update("default", desk.paper("default", annotations=[dict(ANNOTATIONS[0], comment="改主意了：通量可信。")]),
                desk.note(note=NOTE + "\n补：问过了。"))

    def now(key):
        return desk.call(client, "memo.paper_notes", project="default", note_ref=seen[key]["note_ref"], seen_sha256=seen[key]["sha256"])["note"]
    assert (now("ANNO0001")["state"], now("ANNO0001")["comment"]) == ("edited", "改主意了：通量可信。")
    assert now("ANNO0002") == {"note_ref": seen["ANNO0002"]["note_ref"], "state": "deleted", "paper": now("ANNO0001")["paper"]}
    assert now("note")["state"] == "edited"
    desk.update("default", desk.note(problem="ATTACHMENT_MISSING"))  # deleted in Zotero
    assert now("note")["state"] == "deleted"
    with pytest.raises(ValueError, match="EVIDENCE_NOT_FOUND"):  # the excerpt it was read from is gone
        desk.call(client, "memo.read_evidence", project="default", evidence_id=seen["ANNO0002"]["evidence_ids"][0])


def test_a_withdrawn_grant_and_an_offline_library_say_so(desk):
    client = desk.client([desk.grant("default")])
    [ref] = [n["note_ref"] for n in desk.call(client, "memo.paper_notes", project="default", query="通量")["papers"][0]["notes"]]
    library = desk.connections.save("default", "Zotero", "zotero", desk.libraries["default"]["root"], desk.libraries["default"]["id"],
                                    desk.libraries["default"]["revision"], enabled=False)
    notes = desk.call(client, "memo.paper_notes", project="default")["papers"][0]["notes"]
    assert {n["state"] for n in notes} == {"offline"} and all("evidence_ids" not in n for n in notes) and notes[0]["text"] == NOTE
    desk.connections.save("default", "Zotero", "zotero", library["root"], library["id"], library["revision"], enabled=True)
    client = desk.ws.developer.save(dict({k: client[k] for k in ("name", "enabled", "agent", "projects", "connection_ids", "scopes")},
                                         private_notes=[desk.grant("default", read=False)]), client["id"], client["revision"])
    said = desk.call(client, "memo.paper_notes", project="default")
    assert (said["papers"], said["gaps"], said["access"][0]["state"]) == ([], ["not_granted"], "revoked")
    assert desk.call(client, "memo.paper_notes", project="default", note_ref=ref)["note"] == {"note_ref": ref, "state": "revoked"}
    with pytest.raises(ValueError, match="PRIVATE_NOTES_REVOKED"):
        desk.call(client, "memo.read_evidence", project="default", evidence_id=desk.excerpt("default"))
    assert private(desk.call(client, "memo.search", project="default", query="通量 高估 permeate")["results"]) == []


def test_a_client_saved_without_its_grants_keeps_them(desk):
    client = desk.client([desk.grant("default")])
    again = desk.ws.developer.save({k: client[k] for k in ("name", "enabled", "agent", "projects", "connection_ids", "scopes")},
                                   client["id"], client["revision"])
    assert again["private_notes"] == [desk.grant("default")]
    for wrong in ([desk.grant("default", read=False, model=True)], [desk.grant("default")] * 2, [{"connection_id": desk.libraries["default"]["id"]}]):
        with pytest.raises(ValueError, match="CLIENT_PRIVATE_NOTES_INVALID"):
            desk.client(wrong)
    folder = desk.connections.save("default", "Folder", "folder", desk.libraries["default"]["root"])
    with pytest.raises(ValueError, match="CLIENT_CONNECTION_SCOPE_INVALID"):  # only a Zotero library's
        desk.client([{"connection_id": folder["id"], "read": True, "model": False}])


# ② the same PDF in two projects, one granted: nothing of the other

def test_the_other_projects_notes_are_not_there_at_all(desk):
    client = desk.client([desk.grant("default")], scopes=("read", "events", "export"), connections=[desk.libraries[desk.other]["id"]])
    searched = desk.call(client, "memo.search", project=desk.other, query="通量 高估 读后记")
    assert private(searched["results"]) == [] and searched["stale_excluded"] == 0
    assert private(desk.call(client, "memo.search", project="default", query="通量 高估 读后记")["results"])
    said = desk.call(client, "memo.paper_notes", project=desk.other, query="通量")
    assert (said["access"], said["papers"], said["gaps"]) == ([], [], ["not_granted"])
    with pytest.raises(ValueError, match="PRIVATE_NOTE_NOT_FOUND"):
        desk.call(client, "memo.paper_notes", project=desk.other, note_ref=desk.document(desk.other)["id"] + "#ANNO0001")
    for part in (":annotations", ":note"):  # an id kept from before
        with pytest.raises(ValueError, match="EVIDENCE_NOT_FOUND"):
            desk.call(client, "memo.read_evidence", project=desk.other, evidence_id=desk.excerpt(desk.other, part))
    rows = {p["id"]: p for p in desk.call(client, "memo.capabilities")["visible"]["projects"]}
    assert rows["default"]["private_notes"] == 3 and "private_notes" not in rows[desk.other]
    events = told(desk, client)
    assert notes_of(desk, "default") <= events and not notes_of(desk, desk.other) & events
    assert desk.document("default", note=True)["id"] in events and desk.document(desk.other, note=True)["id"] not in events


def test_what_was_made_of_the_other_projects_notes_is_not_given(desk):
    for project in ("default", desk.other):
        desk.ws.submit_draft(project, "Flux doubt", "The flux may be overstated: 通量可能被高估了。", "This paper only.", "One reader's note.",
                             [desk.excerpt(project)])
    connections = [desk.libraries[p]["id"] for p in ("default", desk.other)]
    client = desk.client([desk.grant("default")], scopes=("read", "export", "events"), connections=connections)

    def outputs(project):
        return desk.call(client, "memo.outputs", connection_id=desk.libraries[project]["id"], source_id=desk.document(project)["id"])
    assert [i["title"] for i in outputs("default")["items"] if i["kind"].startswith("KNOWLEDGE_")] == ["Flux doubt"]
    assert outputs("default")["document"]["annotations"] == ANNOTATIONS
    elsewhere = outputs(desk.other)
    assert [i for i in elsewhere["items"] if i["kind"].startswith("KNOWLEDGE_")] == [] and "annotations" not in elsewhere["document"]
    exported = desk.call(client, "memo.export", connection_id=desk.libraries[desk.other]["id"], source_id=desk.document(desk.other)["id"],
                         output_ids=["source-summary"])
    assert "高估" not in open(exported["path"], encoding="utf-8").read()
    with pytest.raises(ValueError, match="DOCUMENT_SCOPE_MISMATCH"):  # the reading note itself
        desk.call(client, "memo.outputs", connection_id=desk.libraries[desk.other]["id"], source_id=desk.document(desk.other, note=True)["id"])
    # The desktop and the companion in Zotero see them as before.
    assert desk.connections.outputs(desk.libraries[desk.other]["id"], desk.document(desk.other)["id"])["document"]["annotations"] == ANNOTATIONS
    for project in ("default", desk.other):  # accepted, the drafts become knowledge of the project
        [draft] = desk.ws.store.list("feedback", project)
        desk.ws.feedback.review(draft["id"], expected_revision=draft["revision"], proposal_hash=draft["proposal_hash"], decision="accept",
                                confirmed=True)

    def knowledge(project):
        found = desk.call(client, "memo.search", project=project, query="flux overstated 高估")
        return [r["title"] for r in found["results"] if r["kind"] == "derived"], found["stale_excluded"]
    assert knowledge("default")[0] and knowledge(desk.other) == ([], 0)
    # A comment edited in Zotero: the knowledge's excerpt is not there any more, and it is still not counted or told of.
    desk.update(desk.other, desk.paper(desk.other, annotations=[dict(ANNOTATIONS[0], comment="改主意了：通量可信。")]))
    assert knowledge(desk.other) == ([], 0)
    made = {a["id"] for a in desk.ws.store.list("artifact", desk.other) if a["kind"] == "derived"}
    assert made and not made & told(desk, client)


# what may go to a model

def test_a_search_asks_no_model_where_notes_may_be_read_but_not_sent(desk, monkeypatch):
    searched = []
    search = desk.ws.index.search
    # A search that may ask a model is not made: none is there, and the DOI services are not asked either.
    monkeypatch.setattr(desk.ws.index, "search", lambda *a, **k: searched.append(k["local"]) or (search(*a, **k) if k["local"] else {"results": []}))
    for model in (False, True):
        desk.call(desk.client([desk.grant("default", model=model)], scopes=("read", "model")), "memo.search", project="default", query="flux")
    assert searched == [True, False]


def test_a_queued_question_is_asked_of_the_whole_project_without_the_notes(desk, tmp_path):
    """Asked for real, of more material than a question may name (32), by a client that may not send the notes."""
    prompts = []

    def model(*, profile_ref, prompt, job_id, response_schema):
        receipt = {"model_name": "m", "execution_receipt": {"status": "PASS", "token_usage": {"input_tokens": 1}}}
        prompts.append(prompt)
        if "words" in response_schema.get("properties", {}):
            return dict(receipt, response={"words": ["flux"]})
        evidence = decode_research_prompt(prompt)["evidence"]
        answer = {"answer": "The flux was 42 LMH [1].", "citations": [e["id"] for e in evidence][:1], "needs_agent": False}
        return dict(receipt, response=dict(answer, opportunities=[]) if "opportunities" in response_schema.get("properties", {}) else answer)
    desk.ws.catalog = lambda: [dict(CHAT), dict(AGENT)]
    desk.ws.model = desk.ws.agent_model = model
    desk.ws.settings_save({"profile_ref": "api:chat"}, desk.ws.settings()["revision"])
    for n in range(33):
        path = tmp_path / "more" / f"run-{n}.md"
        path.parent.mkdir(exist_ok=True)
        path.write_text(f"# Run {n}\n\nThe flux of run {n} was {40 + n} LMH.\n", encoding="utf-8")
        desk.ws.index.add_library_file("default", path=str(path), root=str(path.parent), external_id=f"library:run-{n}", title=f"Run {n}",
                                       expected_hash=digest(path.read_bytes()))
    desk.ws.developer.save_automation({"enabled": True, "max_queued": 20}, 0)
    library = desk.libraries["default"]["id"]
    client = desk.client(scopes=("read", "automation", "model"), connections=[library])
    paper, note = desk.document("default")["id"], desk.document("default", note=True)["id"]

    def asked(kind, request, **more):
        if more.pop("by_app", False):  # as a companion queues it, with some papers
            action = desk.connections.queue(library, kind, question="How high was the flux?", request_id=request, client_id=client["id"],
                                            grant_revision=client["revision"], **more)
        else:
            action = desk.call(client, "memo.job_submit", connection_id=library, kind=kind, question="How high was the flux?", request_id=request, **more)
        desk.connections.pump()
        for future in list(desk.ws.futures.values()):
            future.result(timeout=60)
        return desk.ws.store.get("connector_action", action["id"])
    for kind in ("ask", "agent"):  # of the whole project
        action = asked(kind, "request-all-" + kind)
        assert action["status"] == "DISPATCHED", action.get("error")
        job = desk.ws.store.get("job", action["result"]["job_id"])
        assert job["status"] == "COMPLETE", job.get("error")
        assert len(job["artifact_ids"]) > 32 and not notes_of(desk, "default") & set(job["artifact_ids"])
        assert desk.ws.thread_get(action["result"]["thread_id"])["include_project"]
    # Of some papers: a reading note's title is not named, and a question only of it is not asked.
    action = asked("agent", "request-two-papers", source_ids=[paper, note], by_app=True)
    told = desk.ws.thread_get(action["result"]["thread_id"])["messages"][-2]["text"].splitlines()[-1]
    assert "Coated fibres" in told and "读后记" not in told
    assert asked("agent", "request-the-note", source_id=note)["error"] == "DOCUMENT_SCOPE_MISMATCH"
    assert prompts and not [p for p in prompts if COMMENT in p or NOTE in p or "读后记" in p]


def stand_in(write):
    """A model that searches by the word flux and answers write(job id, what it is sent) -> (text, cited excerpt ids)."""
    def model(*, profile_ref, prompt, job_id, response_schema):
        receipt = {"model_name": "m", "execution_receipt": {"status": "PASS", "token_usage": {"input_tokens": 1}}}
        properties = response_schema.get("properties", {})
        if "words" in properties:
            return dict(receipt, response={"words": ["flux"]})
        text, cited = write(job_id, decode_research_prompt(prompt))
        answer = {"answer": text, "citations": cited, "needs_agent": False}
        return dict(receipt, response=dict(answer, opportunities=[]) if "opportunities" in properties else answer)
    return model


def conversation(desk, model, temporary=False):
    """A conversation of the default project answered by the model (the chat's and the agent's); clients may queue questions."""
    desk.ws.catalog = lambda: [dict(CHAT), dict(AGENT)]
    desk.ws.model = desk.ws.agent_model = model
    desk.ws.settings_save({"profile_ref": "api:chat"}, desk.ws.settings()["revision"])
    desk.ws.developer.save_automation({"enabled": True, "max_queued": 20}, 0)
    return desk.ws.thread_create("default", temporary=temporary)["id"]


def answered(desk, job_id):
    for future in list(desk.ws.futures.values()):
        future.result(timeout=60)
    job = desk.ws.store.get("job", job_id)
    assert job["status"] == "COMPLETE", job.get("error")
    return job


def asked_in(desk, thread, question, request, grants=()):
    """A question a client with these grants queues in the conversation, once answered: what memo.job_status says."""
    library = desk.libraries["default"]["id"]
    client = desk.client(grants, scopes=("read", "automation", "model"), connections=[library])
    action = desk.call(client, "memo.job_submit", connection_id=library, kind="ask", question=question, request_id=request, thread_id=thread)
    desk.connections.pump()
    answered(desk, desk.ws.store.get("connector_action", action["id"])["result"]["job_id"])
    return desk.call(client, "memo.job_status", job_id=action["id"])


def noting(desk, prompts, temporary=False):
    """A conversation of the desktop's with two answers: one given the notes (it says the comment, citing only the paper),
    and one asked of the paper alone that repeats it. prompts: {job id: what the model was sent}."""
    private = notes_of(desk, "default")

    def write(job_id, seen):
        prompts[job_id] = json.dumps(seen, ensure_ascii=False)
        repeats = any(COMMENT in m["text"] for m in seen["recent_messages"])
        if repeats or private & {e["artifact_id"] for e in seen["evidence"]}:
            text = ("As noted before, " if repeats else "I noted: ") + COMMENT + " [1]."
        else:
            text = "The flux was 42 LMH [1]."
        return text, [e["id"] for e in seen["evidence"] if e["artifact_id"] not in private][:1]
    thread = conversation(desk, stand_in(write), temporary)
    answered(desk, desk.ws.ask(thread, "What did I note about the flux?", "request-desk-1")["id"])
    paper = [a for a in desk.document("default")["artifact_ids"] if a not in private]
    answered(desk, desk.ws.ask(thread, "And the flux, again?", "request-desk-2", artifact_ids=paper)["id"])
    return thread


def test_a_question_in_a_conversation_leaves_out_the_answers_made_with_the_notes(desk):
    """Asked in a conversation of the desktop's: an answer that was given the notes (citing only the paper), and the one
    that repeats it, are not told to the model for a client that may not send the notes; with the grant they are."""
    private, prompts = notes_of(desk, "default"), {}
    thread = noting(desk, prompts)
    given, repeated = [m for m in desk.ws.thread_get(thread)["messages"] if m["role"] == "assistant"]
    assert COMMENT in given["text"] and COMMENT in repeated["text"]
    assert not private & {c["artifact_id"] for m in (given, repeated) for c in m["citations"]}
    assert not private & {r["artifact_id"] for r in repeated["evidence_context"]["retained"]}
    for request, grants, told in (("request-none", (), False), ("request-granted", (desk.grant("default", model=True),), True)):
        status = asked_in(desk, thread, "How high was the flux?", request, grants)
        assert (COMMENT in prompts[status["result"]["job_id"]]) is told


def test_a_follow_up_on_the_previous_answer_shows_nothing_of_the_notes(desk):
    """The evidence of the previous answer, asked for in a conversation by a client that may not send the notes: an answer
    that was given them is not the previous one, and a search for more leaves them out; with the grant it is as before."""
    private = notes_of(desk, "default")

    def write(job_id, seen):
        noted = private & {e["artifact_id"] for e in seen["evidence"]}
        return (f"I noted: {COMMENT} [1]." if noted else "It was tested at 1 bar [1]."), [e["id"] for e in seen["evidence"]][:1]
    thread = conversation(desk, stand_in(write))
    paper = [a for a in desk.document("default")["artifact_ids"] if a not in private]
    answered(desk, desk.ws.ask(thread, "At what pressure was it tested?", "request-desk-1", artifact_ids=paper)["id"])
    answered(desk, desk.ws.ask(thread, "What did I note about the flux?", "request-desk-2")["id"])
    first, noted = [m for m in desk.ws.thread_get(thread)["messages"] if m["role"] == "assistant"]
    for n, (question, grants, told) in enumerate((("what evidence is still missing from the previous answer", (), False),
                                                  ("find methods for the previous answer", (), False),
                                                  ("what evidence is still missing from the previous answer", (desk.grant("default", model=True),), True))):
        reply = asked_in(desk, thread, question, f"request-follow-up-{n}", grants)["answer"]
        assert (COMMENT in json.dumps(reply, ensure_ascii=False)) is told
        assert reply["e1_target_answer_id"] == (noted if told else first)["id"]
    # The search for more of an answer that was given them, for such a client.
    check = desk.ws.answer_evidence.check(thread, noted["id"])
    found = lambda held: {r["artifact_id"] for r in desk.ws.answer_evidence.probe(thread, noted["id"], check["binding"], "methods", held=held)["results"]}
    assert private & found(()) and not private & found(private)


@pytest.mark.parametrize("temporary", [False, True])
def test_a_folder_handed_to_an_agent_leaves_out_the_notes_it_may_not_read(desk, tmp_path, temporary):
    """A conversation handed to an Agent's access from the desktop, a temporary one too: without a grant to read the notes,
    its folder has neither them, nor their ids, nor the answers that were given them, and stays valid; with the grant it
    has all of them."""
    from memorive.research.workspace.agents import desktop_handoff
    private, thread = notes_of(desk, "default"), noting(desk, {}, temporary)
    for n, (grants, told) in enumerate((((), False), ((desk.grant("default"),), True))):
        made = desktop_handoff(desk.ws, thread, "Check the flux.", tmp_path / f"handoff-{n}", agent=desk.client(grants)["id"])
        text = "".join(p.read_bytes().decode("utf8", "replace") for p in Path(made["path"]).rglob("*") if p.is_file())
        assert ("I noted: " in text) is told and ("As noted before, " in text) is told
        assert (COMMENT in text) is told and ("读后记" in text) is told
        assert any(i in text for i in private) is told
        assert "at 1 bar" in text
        assert desk.ws.handoffs.validate_desktop(desk.ws.store.get("desktop_handoff", made["id"]))["status"] == "READY"


def test_a_conversation_handed_to_a_command_line_agent_leaves_out_the_notes_it_may_not_read(desk):
    """The same button for a Codex access, which is asked on this computer: without a grant to read the notes, what it is
    sent has neither them nor the answers that were given them; with the grant it has both."""
    prompts = {}
    thread = noting(desk, prompts)
    for n, (grants, told) in enumerate((((), False), ((desk.grant("default"),), True))):
        job = desk.ws.call("memo.agent_dispatch", {"thread_id": thread, "question": "Check the flux.", "request_id": f"request-agent-{n}",
                                                   "agent": desk.client(grants, agent="codex")["id"]}, desktop=True)
        assert answered(desk, job["id"])["kind"] == "agent"
        assert ("I noted: " in prompts[job["id"]]) is told and (COMMENT in prompts[job["id"]]) is told


# what the reader's own is: where it came from

def test_a_tagged_note_is_the_readers_own_and_a_text_attachment_is_not(desk):
    text = desk.files["default"].parent.parent / "TEXT0001" / "minutes.txt"
    text.parent.mkdir()
    text.write_text("Minutes: the module was cleaned with citric acid.\n", encoding="utf-8")
    desk.bring("default", desk.note(note_key="NOTE0002", source_key="ITEM0001:note:NOTE0002", title="Coated fibres · 复核清单",
                                    note="复核清单：只记了一行。", tags=["待复核"]),
               {"item_key": "ITEM0002", "attachment_key": "TEXT0001", "library_id": "1", "title": "Cleaning minutes",
                "source_key": "ITEM0002:TEXT0001", "path": str(text)})
    tagged = next(d for d in desk.ws.store.list("connector_document", "default") if d.get("note_key") == "NOTE0002")
    bibliography = library_artifact("default", tagged["id"] + ":metadata")
    assert bibliography in tagged["artifact_ids"]

    def found(client):
        return desk.call(client, "memo.search", project="default", query="复核清单 待复核 citric acid")["results"]
    assert [r["title"] for r in found(desk.client())] == ["Cleaning minutes"]
    assert bibliography in {r["artifact_id"] for r in found(desk.client([desk.grant("default")]))}
    with desk.ws.store.read() as db:
        excerpt = db.execute("SELECT id FROM chunks WHERE artifact_id=?", (bibliography,)).fetchone()[0]
    with pytest.raises(ValueError, match="EVIDENCE_NOT_FOUND"):
        desk.call(desk.client(), "memo.read_evidence", project="default", evidence_id=excerpt)


def test_a_grant_stays_with_the_project_it_was_given_for(desk):
    fields = {"name": "Agent", "enabled": True, "agent": "", "connection_ids": [], "scopes": ["read"]}
    both = [desk.grant("default"), desk.grant(desk.other)]
    client = desk.ws.developer.save(dict(fields, projects=["default", desk.other], private_notes=both))
    client = desk.ws.developer.save(dict(fields, projects=[desk.other]), client["id"], client["revision"])
    assert client["private_notes"] == [desk.grant(desk.other)]
    client = desk.ws.developer.save(dict(fields, projects=["*"]), client["id"], client["revision"])
    assert client["private_notes"] == [desk.grant(desk.other)]  # giving the project back gives no grant
    # The page sends the table it had: a grant of a project the client has no more is dropped, one given anew is refused.
    client = desk.ws.developer.save(dict(fields, projects=["*"], private_notes=both), client["id"], client["revision"])
    client = desk.ws.developer.save(dict(fields, projects=[desk.other], private_notes=both), client["id"], client["revision"])
    assert client["private_notes"] == [desk.grant(desk.other)]
    with pytest.raises(ValueError, match="CLIENT_CONNECTION_SCOPE_INVALID"):
        desk.ws.developer.save(dict(fields, projects=[desk.other], private_notes=both), client["id"], client["revision"])


def test_a_work_record_does_not_name_a_note_the_agent_may_not_see(desk):
    writer = desk.client([desk.grant("default")], scopes=("read", "work"))
    made = desk.call(writer, "memo.work_update", project="default", name="Flux check",
                     records=[{"kind": "assessment", "text": "The reader doubts the membrane area.", "evidence_ids": [desk.excerpt("default", ":note")]}])

    def evidence(client):
        [record] = desk.call(client, "memo.work_resume", project="default", work_id=made["work"]["work_id"])["records"]
        return record["evidence"][0]
    other = desk.client(scopes=("read", "work"))
    assert "title" not in evidence(other) and evidence(other)["state"] == "gone" and "读后记" in evidence(writer)["title"]
    desk.update("default", desk.note(note=NOTE + "\n补：问过了。"))  # its excerpt is not there any more
    assert "title" not in evidence(other) and "读后记" in evidence(writer)["title"]


def test_a_draft_from_an_answer_does_not_give_sentences_that_cite_a_note_to_an_agent_that_may_not_see_it(desk):
    found = desk.ws.index.search("permeate flux 42 LMH", "default", limit=8)["results"]
    paper, comment = next(r["id"] for r in found if r.get("material") == "document"), desk.excerpt("default")
    thread = desk.ws.thread_create()["id"]  # an answer on the desktop: the paper's flux [1] and the reader's comment on it [2]
    said = "The permeate flux was 42 LMH [1]. The reader thinks it is overstated [2]."
    row = desk.ws.store.get("thread", thread)
    row["messages"].append({"id": "answer", "role": "assistant", "text": said, "answer_version": 1,
                            "citations": [desk.ws.index.read(i, "default") for i in (paper, comment)]})
    desk.ws.store.put("thread", thread, "default", row)
    link = desk.libraries["default"]["id"]
    draft = desk.connections.companion("connector.draft", {  # taken in the Zotero panel, citing only the paper
        "connection_id": link, "title": "Flux", "claim": "c", "scope": "s", "limitations": "l", "evidence_ids": [paper],
        "answer": {"thread_id": thread, "message_id": "answer", "answer_version": 1, "text": "42 LMH. The reader thinks it is overstated"}})

    def sentences(client=None):
        found = (desk.call(client, "memo.outputs", connection_id=link, source_id=desk.document("default")["id"]) if client
                 else desk.connections.outputs(link, desk.document("default")["id"]))
        return next(i["answer"]["sentences"] for i in found["items"] if i["id"] == draft["id"])
    both = [said[:said.index("[1]") + 4], said[said.index("The reader"):]]
    assert sentences() == sentences(desk.client([desk.grant("default")], connections=[link])) == both
    assert sentences(desk.client(connections=[link])) == []


def test_the_desktop_sees_the_notes_as_before(desk):
    found = [r for r in desk.ws.index.search("通量 高估", "default", limit=8)["results"] if r.get("annotation")]
    assert found and found[0]["annotation"]["comment"] == COMMENT
    assert json.dumps(desk.ws.developer.state()["connections"]).count('"annotations": 2') == 2


def test_why_knowledge_made_of_a_note_says_what_it_says_is_not_read_without_the_grant(desk):
    draft = desk.ws.submit_draft("default", "Flux doubt", "The flux may be overstated.", "This paper only.", "One reader's note.",
                                 [desk.excerpt("default")], reason="My own comment says so.")

    def reasons(client):
        return [v["reason"] for e in desk.call(client, "memo.judgment_history", project="default")["entries"] for v in e["versions"]]
    assert reasons(desk.client([desk.grant("default")])) == ["My own comment says so."] and reasons(desk.client()) == []
    with pytest.raises(ValueError, match="KNOWLEDGE_ENTRY_NOT_FOUND"):
        desk.call(desk.client(), "memo.judgment_history", project="default", entry_id=draft["id"])
