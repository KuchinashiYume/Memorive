"""The reader's own Zotero highlights, comments and notes as an Agent's client sees them (research/workspace/private_notes.py):
granted apart for one Zotero connection, and nothing of them without the grant. Made PDFs, no model.
"""
from __future__ import annotations

import json
import shutil

import pytest

from memorive.documents.library.product_controller import paper_row_id
from memorive.research.workspace.evidence import library_artifact
from memorive.research.workspace.service import ResearchWorkspace
from memorive.research.workspace.store import digest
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

    def client(self, grants=(), scopes=("read",), connections=()):
        return self.ws.developer.save({"name": "Agent", "enabled": True, "agent": "", "projects": ["*"], "connection_ids": list(connections),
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
    told, cursor = set(), 0
    while True:
        page = desk.call(client, "memo.events", cursor=cursor, limit=200)
        told |= {e["id"] for e in page["events"]}
        cursor = page["next_cursor"]
        if not page["has_more"]:
            break
    assert notes_of(desk, "default") <= told and not notes_of(desk, desk.other) & told
    assert desk.document("default", note=True)["id"] in told and desk.document(desk.other, note=True)["id"] not in told


def test_what_was_made_of_the_other_projects_notes_is_not_given(desk):
    for project in ("default", desk.other):
        desk.ws.submit_draft(project, "Flux doubt", "The flux may be overstated: 通量可能被高估了。", "This paper only.", "One reader's note.",
                             [desk.excerpt(project)])
    connections = [desk.libraries[p]["id"] for p in ("default", desk.other)]
    client = desk.client([desk.grant("default")], scopes=("read", "export"), connections=connections)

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


# what may go to a model

def test_notes_that_may_not_be_sent_stay_out_of_a_question_and_of_a_model(desk, monkeypatch):
    desk.ws.developer.save_automation({"enabled": True, "max_queued": 20}, 0)
    asked, searched = [], []
    monkeypatch.setattr(desk.ws, "ask", lambda thread_id, question, request_id, artifact_ids=None, **_: asked.append(artifact_ids) or {"id": "job_1"})
    search = desk.ws.index.search
    # A search that may ask a model is not made: none is there, and the DOI services are not asked either.
    monkeypatch.setattr(desk.ws.index, "search", lambda *a, **k: searched.append(k["local"]) or (search(*a, **k) if k["local"] else {"results": []}))
    library = desk.libraries["default"]["id"]
    scopes = ("read", "automation", "model")
    for model in (False, True):
        client = desk.client([desk.grant("default", model=model)], scopes=scopes, connections=[library])
        desk.call(client, "memo.job_submit", connection_id=library, kind="ask", question="How high was the flux?", request_id="request-" + str(model) * 2)
        desk.connections.pump()
        desk.call(client, "memo.search", project="default", query="flux")
    assert asked[0] and not notes_of(desk, "default") & set(asked[0]) and library_artifact("default", desk.document("default")["id"] + ":file") in asked[0]
    assert asked[1] is None and searched == [True, False]


def test_the_desktop_sees_the_notes_as_before(desk):
    found = [r for r in desk.ws.index.search("通量 高估", "default", limit=8)["results"] if r.get("annotation")]
    assert found and found[0]["annotation"]["comment"] == COMMENT
    assert json.dumps(desk.ws.developer.state()["connections"]).count('"annotations": 2') == 2
