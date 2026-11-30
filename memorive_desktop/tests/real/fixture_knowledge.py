"""Read a real PDF page as a project attachment and check the knowledge derived from the library."""
import time
from contextlib import closing

from fixture_files import digest


def knowledge(api, work, catalog, anchors):
    from fixture_exercises import rebuild_project
    research = catalog["research"]
    project = research["project"]
    def state():
        return api.call("memo.state", {"project": project})
    old = next(e for e in state()["feedback"] if e["id"] == research["knowledge"])
    assert old["state"] == "active" and old["human_confirmed"]
    memory = next(e for e in state()["memories"] if e["id"] == research["memory"])
    assert api.call("memo.memory_forget", {"memory_id": memory["id"], "expected_revision": memory["revision"]})["status"] == "FORGOTTEN"
    proposal = api.call("memo.feedback_revise", {"identity": old["id"], "expected_revision": old["revision"],
                        "changes": {"limitations": old["limitations"] + " " + old["scope"]}})
    assert proposal["state"] == "review_pending" and proposal["predecessor"] == old["id"]
    revised = api.call("memo.feedback_review", {"identity": proposal["id"], "expected_revision": proposal["revision"],
                      "proposal_hash": proposal["proposal_hash"], "decision": "accept", "confirmed": True})
    assert revised["state"] == "active" and revised["parents"] == old["parents"]
    health = {x["id"]: x for x in api.call("memo.knowledge_health", {"project": project})["items"]}
    assert health[old["id"]]["state"] == "retracted" and health[revised["id"]]["state"] == "active"
    revoked = api.call("memo.feedback_retract", {"identity": revised["id"], "expected_revision": revised["revision"], "confirmed": True})
    assert revoked["state"] == "retracted"
    rebuild = rebuild_project(api)
    loaded = state()
    assert all(e["id"] != memory["id"] for e in loaded["memories"])
    restored = {row["id"]: row for row in loaded["feedback"]}
    assert restored[old["id"]]["superseded_by"] == revised["id"] and restored[revised["id"]]["state"] == "retracted"
    return {"original": old["id"], "revised": revised["id"], "memory_forgotten": memory["id"], "records_rebuilt": rebuild["records"]}


def restore_index(work, desktop, catalog):
    from fixture_processing import product
    from memorive.research.workspace.rebuild import run
    profile = work / "state/profile"
    data, = profile.rglob("research_workspace_v1.sqlite3")
    saved = work.parent / "original-index"
    saved.mkdir()
    for suffix in ("", "-wal", "-shm", "-journal"):
        path = data.with_name(data.name + suffix)
        if path.is_file():
            assert path.resolve().is_relative_to(work.resolve())
            path.rename(saved / path.name)
    assert not data.exists() and (saved / data.name).is_file()
    report = run(profile)
    assert data.is_file() and not report["problems"] and not report["duplicates"], report
    research = catalog["research"]
    with product(work, desktop) as api:
        state = api.call("memo.state", {"project": research["project"]})
        assert any(p["id"] == research["project"] and p["name"] == research["project_name"] for p in state["projects"])
        assert any(x["id"] == research["knowledge"] and x["state"] == "active" for x in state["feedback"])
        answers = []
        for entry in research["questions"].values():
            thread = api.call("memo.thread_get", {"thread_id": entry["thread"]})
            assert any(m["id"] == entry["answer_id"] and m["text"] == entry["text"] for m in thread["messages"])
            answers.append(entry["answer_id"])
    return {"project": research["project"], "knowledge": research["knowledge"], "answers": answers,
            "rebuilt_records": report["records"]}


def attachment(api, work, catalog, anchors):
    import pypdfium2 as pdfium
    project = catalog["research"]["project"]
    chosen = None
    for paper in anchors["papers"]:
        if "page" not in paper:
            continue
        source = work / "papers" / next(p["name"] for p in catalog["papers"] if p["sha256"] == paper["sha256"])
        with pdfium.PdfDocument(source) as document:
            with closing(document[paper["page"] - 1]) as original, closing(original.get_textpage()) as text_page:
                words = " ".join(text_page.get_text_bounded().split())
            values = [v for v in paper.get("terms", []) if len(v) >= 3 and v in words]
            if not values:
                continue
            target = work.parent / "source-page.pdf"
            with pdfium.PdfDocument.new() as single:
                single.import_pages(document, pages=[paper["page"] - 1])
                single.save(target)
            chosen = paper, source, target, values
            break
    assert chosen, "the fixture must supply at least one anchored PDF page with a text layer"
    paper, source, target, terms = chosen
    with pdfium.PdfDocument(target) as document:
        assert len(document) == 1
        with closing(document[0]) as imported, closing(imported.get_textpage()) as text_page:
            assert " ".join(text_page.get_text_bounded().split()) == words
    thread = api.call("memo.thread_create", {"project": project, "title": paper["question"][:120]})
    job = api.call("memo.attach_files", {"thread_id": thread["id"], "paths": [str(target)]})
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        job = api.call("memo.attachment_status", {"job_id": job["id"]})
        if job["status"] in {"COMPLETE", "PARTIAL"}:
            break
        time.sleep(.25)
    assert job["status"] == "COMPLETE", job["items"]
    item, = job["items"]
    preview = api.call("memo.material_preview", {"project": project, "artifact_id": item["id"]})
    assert preview["artifact"]["page_count"] == 1 and preview["artifact"]["content_hash"] == digest(target)
    assert any(r["page"] == 1 and any(term in r["text"] for term in terms) for r in preview["evidence"])
    assert digest(source) == paper["sha256"]
    return {"original": paper["sha256"], "original_page": paper["page"], "attachment": digest(target), "job": job["id"]}
