"""Exercise the desktop, scoped agent and connectors on a writable copy of real documents."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

from fixture_files import digest
from fixture_processing import product, read_json, save_json


def agent(api, project, scopes, connection_ids=()):
    user = api.call("memo.developer_save", {"config": {"name": "Document QA", "enabled": True,
                    "projects": [project], "connection_ids": list(connection_ids), "scopes": scopes}})
    args = api.call("memo.developer_config", {"client_id": user["id"]})["command"]

    def call(method, body, error=None):
        process = subprocess.run([*args, "--call", method], input=json.dumps(body, ensure_ascii=False), text=True,
                                 encoding="utf-8", capture_output=True, timeout=90)
        if error is not None:
            assert process.returncode and error in process.stderr, (method, process.stderr[-350:])
            return
        assert process.returncode == 0, (method, process.stderr[-350:])
        return json.loads(process.stdout)
    return call


def restricted_research(api, work, catalog, anchors):
    research = catalog["research"]
    project = research["project"]
    call = agent(api, project, ["read", "draft", "work"])
    evidence = []
    for paper in anchors["papers"]:
        query = " ".join(paper.get("terms", [])) or paper["question"]
        material = research["materials"][paper["sha256"]]
        result = call("memo.search", {"project": project, "query": query, "artifact_ids": material, "limit": 8})
        assert result["results"], paper.get("key", paper["sha256"])
        for hit in result["results"]:
            ref = call("memo.read_evidence", {"project": project, "evidence_id": hit["id"],
                       "expected_hash": hit["content_hash"]})
            assert ref["artifact_id"] in material and ref["source_content_hash"].casefold() == paper["sha256"]
            if not any(row["source_content_hash"] == ref["source_content_hash"] for row in evidence):
                evidence.append(ref)
                break
    ref = evidence[0]
    call("memo.read_evidence", {"project": "default", "evidence_id": ref["id"]}, "CLIENT_PROJECT_DENIED")
    call("memo.read_evidence", {"project": project, "evidence_id": ref["id"],
         "expected_hash": "0" * 64}, "EVIDENCE_VERSION_CONFLICT")
    entry = next(e for e in research["questions"].values() if e.get("citations"))
    chosen = entry["citations"][0]
    pack = api.call("memo.handoff", {"thread_id": entry["thread"], "question": entry["question"], "evidence_ids": [chosen["id"]]})
    exported = api.call("memo.export_handoff", {"handoff_id": pack["id"]})
    on_disk = read_json(Path(exported["path"]).with_name("handoff.json"))
    assert on_disk["content_hash"] == pack["content_hash"] and on_disk["source_versions"] == pack["source_versions"]
    original = call("memo.read_evidence", {"project": project, "evidence_id": chosen["id"], "expected_hash": chosen["content_hash"]})
    quote = " ".join(original["text"].split())[:200]
    quote = re.sub(r"\s+\S*$", "", quote) or quote
    # Keep literal source words. Avoid interpreting a publication's numeric bibliography markers as answer citations.
    quote = re.split(r"\[\d+\]", quote)[0] or " ".join(original["text"].split())[-100:]
    quote = quote.strip()
    coverage = [{"artifact_id": item["id"], "status": "partial" if item["id"] == original["artifact_id"] else "unread",
                 "gaps": "Only this source excerpt was returned."} for item in pack["source_versions"]]
    body = {"project": project, "handoff_id": pack["id"], "handoff_hash": pack["content_hash"],
            "request_id": "quoted-return-" + pack["id"][-18:], "answer": quote,
            "claims": [{"text": quote, "kind": "source_statement", "supports": [
                {"evidence_id": chosen["id"], "content_hash": chosen["content_hash"], "quote": quote}]}], "coverage": coverage}
    returned = call("memo.skill_answer", body)
    assert call("memo.skill_answer", body) == returned
    reopened = api.call("memo.thread_get", {"thread_id": entry["thread"]})
    assert sum(m["id"] == returned["answer_id"] for m in reopened["messages"]) == 1
    work_row = call("memo.work_update", {"project": project, "name": entry["question"][:90], "records": [
                    {"kind": "decision", "text": "Verify against the selected source.", "source": chosen["id"],
                     "evidence_ids": [chosen["id"]]}]})
    identity = work_row["work"]["work_id"]
    resumed = call("memo.work_resume", {"project": project, "work_id": identity})
    assert resumed["records"][0]["by"] == "Document QA" and resumed["records"][0]["source"] == chosen["id"]
    rebuild = rebuild_project(api)
    after = call("memo.work_resume", {"project": project, "work_id": identity})
    assert after["records"] == resumed["records"] and after["work"]["work_id"] == identity
    return {"source_hashes": [e["source_content_hash"] for e in evidence], "return_id": returned["answer_id"],
            "work": identity, "records_rebuilt": rebuild["records"]}


def rebuild_project(api):
    api.call("memo.rebuild_index", {"check": False})
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        receipt = api.call("memo.memory_folder", {})["rebuild"]
        if receipt and receipt["state"] not in {"WAITING", "RUNNING"}:
            assert receipt["state"] == "DONE" and receipt["problems"] == 0, receipt
            return receipt
        time.sleep(.25)
    raise AssertionError("the copied project's index rebuild did not finish")


def connections(api, work, catalog, anchors):
    project = catalog["research"]["project"]
    paper = next((p for p in anchors["papers"] if p.get("title_from_pdf")), None) or anchors["papers"][0]
    original = next(p for p in catalog["papers"] if p["sha256"] == paper["sha256"])
    title = paper.get("title_from_pdf", original["name"])
    root = work.parent / "connected"
    notes = root / "notes"
    notes.mkdir(parents=True)
    note = notes / "reading.md"
    text = "# " + title + "\n\n" + paper["question"] + "\n"
    note.write_text(text, encoding="utf-8")
    library = root / "bibliography"
    pdf = library / "storage/PDF00001" / original["name"]
    pdf.parent.mkdir(parents=True)
    shutil.copyfile(work / "papers" / original["name"], pdf)
    assert digest(pdf) == original["sha256"]
    def bring(provider, path, options):
        config = api.call("memo.connection_save", {"project": project, "name": provider, "provider": provider,
                          "root": str(path), "writeback": True})
        preview = api.call("memo.connection_preview", {"connection_id": config["id"], **options})
        assert preview["counts"]["new"] == 1, preview["counts"]
        confirmation = api.call("memo.connection_commit", {"preview_id": preview["id"], "preview_hash": preview["preview_hash"]})
        assert confirmation["status"] == "COMPLETE"
        return config, preview["items"][0]
    obsidian, entry = bring("obsidian", notes, {"paths": [note.name]})
    item = {"source_key": "ITEM0001:PDF00001", "item_key": "ITEM0001", "attachment_key": "PDF00001",
            "library_id": "1", "title": title, "path": str(pdf), "version": "1", "annotations": []}
    zotero, reference = bring("zotero", library, {"items": [item]})
    extra = "\n" + paper.get("oracle", title) + "\n"
    note.write_text(text + extra, encoding="utf-8")
    updated = api.call("memo.connection_refresh", {"connection_id": obsidian["id"]})
    assert len(updated["changed"]) == 1 and note.read_text(encoding="utf-8") == text + extra
    assert api.call("memo.connection_refresh", {"connection_id": obsidian["id"]})["changed"] == []
    client = agent(api, project, ["writeback"], [obsidian["id"], zotero["id"]])
    import html
    for conn, origin, note_id, fmt in ((obsidian, entry, "Memorive/reading.md", "markdown"),
                                       (zotero, reference, "NOTE0001", "html")):
        personal = paper["question"] if fmt == "markdown" else "<p>" + html.escape(paper["question"]) + "</p>"
        binding = {"connection_id": conn["id"], "source_id": origin["source_id"], "external_note_id": note_id, "format": fmt}
        plan = client("memo.writeback_prepare", {**binding, "existing_text": personal})
        assert plan["status"] == "PREPARED" and personal in plan["text"]
        ack = {"connection_id": conn["id"], "plan_id": plan["id"], "text_hash": plan["text_hash"]}
        if fmt == "html":
            ack.update(host_note_id=note_id, host_text=plan["text"])
        client("memo.writeback_ack", ack)
        revised = client("memo.writeback_prepare", {**binding, "existing_text": plan["text"]})
        assert revised["status"] == "PREPARED" and personal in revised["text"] and digest(pdf) == original["sha256"]
    offline = pdf.with_suffix(".offline")
    pdf.rename(offline)
    try:
        removed = api.call("memo.connection_refresh", {"connection_id": zotero["id"]})
        assert len(removed["missing"]) == 1
    finally:
        offline.rename(pdf)
    restored = api.call("memo.connection_refresh", {"connection_id": zotero["id"]})
    assert len(restored["changed"]) == 1 and digest(pdf) == original["sha256"]
    return {"note": entry["source_id"], "pdf": reference["source_id"], "sha256": original["sha256"]}


def storage(api, work, catalog, anchors):
    from memorive.platform.windows_paths import plain_path
    paper = catalog["papers"][0]
    source = work / "papers" / paper["name"]
    rename = api.call("library.rename_paper", {"artifact_id": paper["card_id"], "short_name": "Verified source"})
    assert rename["status"] == "RENAMED"
    reopened = api.call("library.get_artifact", {"artifact_id": paper["card_id"]})["artifact"]
    assert reopened["short_name"] == "Verified source"
    second = work.parent / "second-storage"
    second.mkdir()
    loc = api.call("storage.add", {"path": str(second)})["location_id"]
    api.call("storage.move", {"papers": [paper["sha256"].upper()], "location_id": loc})
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        rows = api.call("storage.moves", {})["moves"]
        if not rows:
            break
        assert all(row["state"] not in {"FAILED", "ERROR", "OFFLINE"} for row in rows), rows
        time.sleep(.5)
    from fixture_cold import located_source
    actual = plain_path(located_source(api, paper["card_id"]))
    assert actual.is_relative_to(second.resolve()) and digest(actual) == digest(source) == paper["sha256"]
    staged = api.stage_inbox_paths([str(source)])
    command = {"paths": staged["paths"], "source_kind": "picker", "request_id": "duplicate-" + paper["sha256"][:28]}
    first = api.call("inbox.import_paths", command)
    again = api.call("inbox.import_paths", command)
    assert first["items"][0]["item"]["item_id"] == again["items"][0]["item"]["item_id"]
    assert first["items"][0]["item"]["content_sha256"].casefold() == paper["sha256"]
    return {"job": paper["job"], "original_sha": digest(actual), "location": loc, "inbox": first["items"][0]["item"]["item_id"]}


if __name__ == "__main__":
    work, desktop, output = map(Path, sys.argv[1:4])
    sys.path[:0] = [str(desktop / "source"), str(desktop / "product/desktop")]
    from fixture_cold import model_receipts
    assert os.environ.get("MEMORIVE_TEST_COLD_OPEN") == "1"
    before = model_receipts(work)
    catalog = read_json(work / "catalog.json")
    anchors = read_json(work / "anchors.json") if (work / "anchors.json").is_file() else {"papers": [
        {"sha256": p["sha256"], "question": next(e["question"] for e in catalog["research"]["questions"].values()
          if e["source_sha256"] == [p["sha256"]])} for p in catalog["papers"]]}
    from fixture_knowledge import knowledge, attachment, restore_index
    from fixture_activity import activity
    exercises = {"agent": restricted_research, "connections": connections, "storage": storage,
                 "knowledge": knowledge, "attachment": attachment, "activity": activity}
    if sys.argv[4] == "restore":
        result = restore_index(work, desktop, catalog)
    else:
        with product(work, desktop) as api:
            result = exercises[sys.argv[4]](api, work, catalog, anchors)
    assert before == model_receipts(work)
    save_json(output, result)
