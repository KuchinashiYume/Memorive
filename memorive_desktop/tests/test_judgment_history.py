"""Why the knowledge entries of a project say what they say, read back by another agent and by the window
(research/workspace/judgment_history.py: memo.judgment_history). Material is written in a temporary folder; no model.
"""
from __future__ import annotations

import hashlib

import pytest

from memorive.research.workspace.service import ResearchWorkspace

DRAFT = {"title": "K12 doubles at 37 C", "claim": "Growth doubled after 20 minutes.", "scope": "Strain K12 in one medium.",
         "limitations": "One laboratory, three runs."}
PAPER = "\n".join(f"{n:03d} Growth of strain K12 was measured every hour at 37 C in the same medium." for n in range(1, 41))


@pytest.fixture
def workspace(tmp_path):
    opened = ResearchWorkspace(tmp_path / "workspace", catalog=lambda: [])
    yield opened
    opened.close()


def excerpts(workspace, tmp_path, project="default"):
    """Excerpts of a paper added to a project."""
    folder = tmp_path / ("library-" + project)
    folder.mkdir()
    paper = folder / "k12.md"
    paper.write_bytes(PAPER.encode("utf-8"))
    added = workspace.index.add_library_file(project, path=paper, root=folder, external_id="k12.md",
                                             expected_hash=hashlib.sha256(paper.read_bytes()).hexdigest(), title="K12",
                                             material_layer="cleaned")
    with workspace.store.read() as db:
        return [r["id"] for r in db.execute("SELECT id FROM chunks WHERE artifact_id=? ORDER BY line_start", (added["id"],))]


def desk(workspace, method, **p):
    return workspace.call(method, p, desktop=True)


def decide(workspace, version, decision="accept", **reason):
    row = workspace.store.get("feedback", version["id"])
    return desk(workspace, "memo.feedback_review", identity=row["id"], expected_revision=row["revision"], proposal_hash=row["proposal_hash"],
                decision=decision, confirmed=True, **reason)


def agent(workspace, *projects):
    return workspace.developer.save({"name": "Reviewer agent", "enabled": True, "projects": list(projects or ["default"]), "connection_ids": [],
                                     "scopes": ["read", "draft", "work"]})["id"]


def read_back(workspace, client, project="default", **p):
    return workspace.developer.call(client, "memo.judgment_history", {"project": project, **p})


def test_a_statement_accepted_replaced_and_withdrawn_is_read_back_version_by_version(workspace, tmp_path):
    cited = excerpts(workspace, tmp_path)[:2]
    first = desk(workspace, "memo.propose_feedback", project="default", **DRAFT, evidence_ids=cited[:1], reason="Three runs agree.")
    decide(workspace, first, reason="Checked the plate counts.")
    first = workspace.store.get("feedback", first["id"])
    second = desk(workspace, "memo.feedback_revise", identity=first["id"], expected_revision=first["revision"],
                  changes={"claim": "Growth doubled after 25 minutes."}, evidence_ids=cited, reason="The second run was slower.")
    decide(workspace, second)
    second = workspace.store.get("feedback", second["id"])
    desk(workspace, "memo.feedback_retract", identity=second["id"], expected_revision=second["revision"], confirmed=True,
         reason="The medium was contaminated.")
    second = workspace.store.get("feedback", second["id"])
    third = desk(workspace, "memo.feedback_revise", identity=second["id"], expected_revision=second["revision"],
                 changes={"claim": "Growth doubled after 30 minutes."})
    [entry] = read_back(workspace, agent(workspace))["entries"]
    one, two, three = entry["versions"]
    assert (entry["entry_id"], entry["in_force"]) == (first["id"], None) and [v["version_id"] for v in entry["versions"]] == [
        first["id"], second["id"], third["id"]]
    assert [(v["state"], v["claim"], v["reason"]) for v in entry["versions"]] == [
        ("retracted", "Growth doubled after 20 minutes.", "Three runs agree."),
        ("retracted", "Growth doubled after 25 minutes.", "The second run was slower."),
        ("review_pending", "Growth doubled after 30 minutes.", None)]
    assert [(d["decision"], d["reason"], d.get("successor")) for d in one["decisions"]] == [
        ("accept", "Checked the plate counts.", None), ("supersede", None, second["id"])]
    assert [(d["decision"], d["reason"]) for d in two["decisions"]] == [("accept", None), ("retract", "The medium was contaminated.")]
    assert three["decisions"] == [] and "made_from" not in one and (two["made_from"], three["made_from"]) == (one["version_id"], two["version_id"])
    assert [sorted(e["id"] for e in v["evidence"]) for v in entry["versions"]] == [cited[:1], sorted(cited), sorted(cited)]
    assert all(e["title"] == "K12" and "state" not in e for e in two["evidence"])
    assert entry["open"] == [{"version_id": three["version_id"], "item": "awaiting_review"}]
    assert {(v["proposed_by"]["as"]) for v in entry["versions"]} == {"user"} and all(
        d["by"] == {"as": "user"} and d["at"] for v in (one, two) for d in v["decisions"])
    # The same entry asked for by one of its versions, and as the window reads it.
    assert read_back(workspace, agent(workspace), entry_id=three["version_id"])["entries"] == [entry]
    assert desk(workspace, "memo.judgment_history", project="default")["entries"] == [entry]


def test_two_projects_keep_their_own_decisions_and_an_agents_draft_keeps_its_author(workspace, tmp_path):
    other = workspace.project_save("Elsewhere")["id"]
    client = agent(workspace, "default", other)
    drafts = {project: workspace.developer.call(client, "memo.submit_draft", {
        "project": project, **DRAFT, "evidence_ids": excerpts(workspace, tmp_path, project)[:1],
        **({"reason": "The methods section says so."} if project == "default" else {})}) for project in ("default", other)}
    decide(workspace, drafts["default"])
    decide(workspace, drafts[other], "reject", reason="Another medium was used here.")
    [mine], [theirs] = read_back(workspace, client)["entries"], read_back(workspace, client, other)["entries"]
    assert [(v["state"], v["reason"], v["proposed_by"]) for v in mine["versions"]] == [
        ("active", "The methods section says so.", {"as": "agent", "name": "Reviewer agent"})]
    assert [(v["state"], v["reason"], [d["reason"] for d in v["decisions"]]) for v in theirs["versions"]] == [
        ("rejected", None, ["Another medium was used here."])]
    assert mine["in_force"] == drafts["default"]["id"] and mine["versions"][0]["excerpt_id"]
    with pytest.raises(ValueError, match="KNOWLEDGE_ENTRY_NOT_FOUND"):
        read_back(workspace, client, other, entry_id=mine["entry_id"])
    with pytest.raises(ValueError, match="CLIENT_PROJECT_DENIED"):
        read_back(workspace, agent(workspace), other)
    # Only the person on this computer decides; an agent cannot name another proposer either.
    for method in ("memo.feedback_review", "memo.feedback_retract", "memo.feedback_revise"):
        with pytest.raises(ValueError, match="API_METHOD_NOT_FOUND"):
            workspace.developer.call(client, method, {"identity": theirs["entry_id"]})
    with pytest.raises(ValueError, match="API_ARGUMENTS_INVALID"):
        workspace.developer.call(client, "memo.submit_draft", {"project": "default", **DRAFT, "evidence_ids": ["ev_1"], "proposer": {"as": "user"}})


def test_a_version_decided_before_decisions_were_kept_says_what_it_can(workspace, tmp_path):
    cited = excerpts(workspace, tmp_path)[:1]
    old = desk(workspace, "memo.propose_feedback", project="default", **DRAFT, evidence_ids=cited)
    decide(workspace, old)
    row = workspace.store.get("feedback", old["id"])  # as a version saved before has it
    workspace.store.put("feedback", old["id"], "default", {k: v for k, v in row.items() if k not in {"judgments", "proposer", "reason"}})
    [entry] = desk(workspace, "memo.judgment_history", project="default")["entries"]
    [version] = entry["versions"]
    assert (version["proposed_by"], version["reason"], [(d["decision"], d["reason"]) for d in version["decisions"]]) == (
        {"as": "user"}, None, [("accept", None)])
    assert version["decisions"][0]["at"] and entry["in_force"] == old["id"]


def test_an_agent_reads_which_version_of_an_entry_a_work_record_rests_on(workspace, tmp_path):
    cited = excerpts(workspace, tmp_path)[:1]
    first = desk(workspace, "memo.propose_feedback", project="default", **DRAFT, evidence_ids=cited)
    decide(workspace, first)
    note = workspace.store.get("feedback", first["id"])["evidence_id"]
    client = agent(workspace)
    made = workspace.developer.call(client, "memo.work_update", {"project": "default", "name": "Growth", "records": [
        {"kind": "assessment", "text": "K12 doubles in 20 minutes.", "evidence_ids": [note]}]})

    def rests_on():
        [record] = workspace.developer.call(client, "memo.work_resume", {"project": "default", "work_id": made["work"]["work_id"]})["records"]
        return record["evidence"][0]
    assert rests_on()["knowledge"] == {"version_id": first["id"], "state": "active"}
    row = workspace.store.get("feedback", first["id"])
    second = desk(workspace, "memo.feedback_revise", identity=row["id"], expected_revision=row["revision"], changes={"claim": "It doubles in 25."},
                  reason="Recounted.")
    decide(workspace, second)
    assert rests_on()["knowledge"] == {"version_id": first["id"], "state": "retracted", "superseded_by": second["id"]}
    assert rests_on()["state"] == "gone"
