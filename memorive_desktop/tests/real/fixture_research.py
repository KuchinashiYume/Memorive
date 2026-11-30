"""Build cited research conversations from PDFs already processed through the inbox."""
from __future__ import annotations

from decimal import Decimal
import hashlib
import re
import time
import unicodedata

from fixture_processing import read_json, save_json


def wait_job(api, identity):
    limit = time.monotonic() + 900
    while time.monotonic() < limit:
        job = api.call("memo.job_status", {"job_id": identity})
        if job["status"] in {"COMPLETE", "ERROR", "CANCELLED", "INTERRUPTED"}:
            assert job["status"] == "COMPLETE", (identity, job.get("error"), job["status"])
            return job
        time.sleep(1)
    raise AssertionError(f"research job is still pending: {identity}")


def verify_answer(api, project, question, message):
    expected = {digest.casefold() for digest in question["source_sha256"]}
    refs = []
    for citation in message.get("citations", []):
        read = api.call("memo.read_evidence", {"project": project, "evidence_id": citation["id"],
                                              "expected_hash": citation["content_hash"]})
        assert read["source_content_hash"].casefold() in expected, "citation outside the chosen documents"
        evidence = {key: read.get(key) for key in
                    ("id", "artifact_id", "source_content_hash", "content_hash", "chunk_hash", "page", "line_start", "line_end", "material_layer")}
        evidence["source_locations"] = [r["source_location"] for r in read.get("structure_refs", []) if r.get("source_location")]
        evidence["excerpt"] = read["text"]
        refs.append(evidence)
    text = unicodedata.normalize("NFKC", message["text"]).casefold()
    numeric_text = re.sub(r"(?<=\d),(?=\d{3}(?:[^\d]|$))", "", text)
    numbers = {Decimal(value) for value in re.findall(r"(?<![\d.])\d+(?:\.\d+)?(?!\d)", numeric_text)}
    found = [v for v in question["answer_values"]
             if (Decimal(v) in numbers if re.fullmatch(r"\d+(?:\.\d+)?", v) else v.casefold() in text)]
    return {"answer_id": message["id"], "text": message["text"], "citations": refs, "values_found": found,
            "all_selected_sources_cited": {str(r["source_content_hash"]).casefold() for r in refs} == expected}


def prepare_research(api, work, anchors, refs, *, project_name):
    journal = work / "research-preparation.json"
    record = read_json(journal) if journal.exists() else {"questions": {}, "materials": {}}
    if "project" not in record:
        # A stable id recovers an interrupted create without importing twice.
        identity = "project_" + hashlib.sha256(project_name.encode()).hexdigest()[:24]
        state = api.call("memo.state", {})
        project = next((item for item in state["projects"] if item["id"] == identity), None)
        project = project or api.call("memo.project_save", {"name": project_name, "project": identity})
        record.update(project=project["id"], project_name=project_name)
        save_json(journal, record)
    project = record["project"]
    settings = api.call("memo.state", {"project": project})["settings"]
    if not record["questions"]:
        api.call("memo.settings_save", {"config": {"context_chars": 16000, "recent_messages": 4},
                 "expected_revision": settings["revision"]})
    offered = api.call("memo.library_list", {})["items"]
    for paper in anchors["papers"]:
        digest = paper["sha256"]
        if digest in record["materials"]:
            continue
        materials = [item for item in offered if item["document_id"].casefold() == "doc_" + digest
                     and item["kind"] in {"CORE_RAW_DOCUMENT", "CORE_CARD", "CORE_ANALYSIS"}]
        assert {item["kind"] for item in materials} == {"CORE_RAW_DOCUMENT", "CORE_CARD", "CORE_ANALYSIS"}, digest
        added = api.call("memo.library_add", {"project": project, "artifacts": [
            {"id": item["id"], "content_hash": item["content_hash"]} for item in materials]})
        assert added["status"] == "PASS" and added["indexed"] == len(materials), added.get("failures")
        record["materials"][digest] = [item["id"] for item in added["items"]]
        save_json(journal, record)
    questions = [dict(row, source_sha256=[row["sha256"]]) for row in anchors["papers"]]
    if anchors.get("comparison"):
        questions.append(anchors["comparison"])
    for question in questions:
        key = hashlib.sha256(question["question"].encode()).hexdigest()[:32]
        entry = record["questions"].setdefault(key, {"question": question["question"],
                                                     "source_sha256": question["source_sha256"]})
        if entry.get("answer_id"):
            continue
        materials = [m for digest in question["source_sha256"] for m in record["materials"][digest]]
        if "thread" not in entry:
            thread = api.call("memo.thread_create", {"project": project, "title": question["question"][:120]})
            entry["thread"] = thread["id"]
            save_json(journal, record)
        if "job" not in entry:
            thread = api.call("memo.thread_get", {"thread_id": entry["thread"]})
            api.call("memo.thread_configure", {"thread_id": entry["thread"], "expected_revision": thread["revision"],
                     "changes": {"profile_ref": refs["claude-code"], "scope": "conversation", "artifact_ids": materials}})
            job = api.call("memo.ask", {"thread_id": entry["thread"], "request_id": "question-" + key,
                                        "question": question["question"], "artifact_ids": materials})
            entry["job"] = job["id"]
            save_json(journal, record)
        wait_job(api, entry["job"])
        thread = api.call("memo.thread_get", {"thread_id": entry["thread"]})
        message = next(item for item in reversed(thread["messages"]) if item["role"] == "assistant")
        entry.update(verify_answer(api, project, question, message))
        save_json(journal, record)
    return record


def check_named_tables(api, work, record, anchors, refs):
    """Repeat a table question after a selector change if it previously had only secondary evidence."""
    journal = work / "research-preparation.json"
    for paper in anchors["papers"]:
        label = str(paper.get("location", ""))
        if not re.fullmatch(r"(?:Table|表)\s*[sS]?\d+(?:\.\d+)*[A-Za-z]?", label, flags=re.I):
            continue
        key = hashlib.sha256(paper["question"].encode()).hexdigest()[:32]
        entry = record["questions"][key]
        def cites_table(answer):
            return any(ref["material_layer"] == "original" and ref["page"] == paper["page"]
                       and ("<tr" in ref["excerpt"].lower() or "|" in ref["excerpt"])
                       for ref in answer["citations"])
        if cites_table(entry):
            continue
        if not re.search(r"table|表", paper["question"], re.I):
            continue
        before = record.setdefault("prior_table_answers", {})
        before.setdefault(key, dict(entry))
        retry = record.setdefault("table_rechecks", {}).setdefault(key, {})
        settings = api.call("memo.state", {"project": record["project"]})["settings"]
        if settings["context_chars"] != 16000:
            api.call("memo.settings_save", {"config": {"context_chars": 16000, "recent_messages": 4},
                     "expected_revision": settings["revision"]})
        if "thread" not in retry:
            thread = api.call("memo.thread_create", {"project": record["project"], "title": paper["question"][:120]})
            retry["thread"] = thread["id"]
            save_json(journal, record)
        materials = record["materials"][paper["sha256"]]
        if "job" not in retry:
            thread = api.call("memo.thread_get", {"thread_id": retry["thread"]})
            api.call("memo.thread_configure", {"thread_id": retry["thread"], "expected_revision": thread["revision"],
                     "changes": {"profile_ref": refs["claude-code"], "scope": "conversation", "artifact_ids": materials}})
            job = api.call("memo.ask", {"thread_id": retry["thread"], "request_id": "table-source-" + key,
                       "question": paper["question"], "artifact_ids": materials})
            retry["job"] = job["id"]
            save_json(journal, record)
        wait_job(api, retry["job"])
        thread = api.call("memo.thread_get", {"thread_id": retry["thread"]})
        message = next(m for m in reversed(thread["messages"]) if m["role"] == "assistant")
        checked = verify_answer(api, record["project"], dict(paper, source_sha256=[paper["sha256"]]), message)
        retry.update(checked)
        save_json(journal, record)
        assert cites_table(checked) and checked["values_found"] == paper["answer_values"], paper["question"]
        entry.update(retry)
        save_json(journal, record)
    return record


def review_answer(api, work, record, refs, anchors):
    journal = work / "research-preparation.json"
    by_question = {p["question"]: p for p in anchors["papers"]}
    candidates = [e for e in record["questions"].values() if e.get("citations") and e.get("all_selected_sources_cited") and e["question"] in by_question
                  and e["values_found"] == by_question[e["question"]]["answer_values"]]
    assert candidates, "no answer matches the independent PDF anchors"
    # The reviewer receives every retained excerpt, including ones not cited in the final answer.
    checks = {row["answer_id"]: api.call("memo.answer_check", {"thread_id": row["thread"], "answer_id": row["answer_id"]})
              for row in candidates}
    if "reviewed_answer" in record:
        entry = next(row for row in candidates if row["answer_id"] == record["reviewed_answer"])
    else:
        entry = min(candidates, key=lambda row: sum(len(r["text"]) for r in checks[row["answer_id"]]["retained_evidence"]))
    check = checks[entry["answer_id"]]
    assert check["freshness"] == "CURRENT" and check["claims"]
    reviewer = next(option for option in check["review_options"] if option["profile_ref"] == refs["codex-cli"])
    if "review_job" not in record:
        expected = by_question[entry["question"]]["answer_values"]
        chosen = next((claim for claim in check["claims"] if any(v in claim["review_text"] for v in expected)), check["claims"][0])
        claim_ids = [chosen["id"]]
        job = api.call("memo.answer_review", {"thread_id": entry["thread"], "answer_id": entry["answer_id"],
                       "expected_binding": check["binding"], "claim_ids": claim_ids, "profile_ref": reviewer["profile_ref"],
                       "profile_hash": reviewer["binding_hash"], "request_id": "review-" + entry["answer_id"][-24:]})
        record.update(review_job=job["id"], reviewed_answer=entry["answer_id"])
        save_json(journal, record)
    wait_job(api, record["review_job"])
    if "knowledge" not in record:
        oracle = by_question[entry["question"]]
        draft = api.call("memo.propose_feedback", {"project": record["project"], "title": entry["question"][:140],
                         "claim": oracle["oracle"], "scope": oracle["location"],
                         "limitations": f"Reference limited to the selected PDF, page {oracle['page']}.",
                         "evidence_ids": [r["id"] for r in entry["citations"][:5]]})
        if draft["state"] == "review_pending":
            draft = api.call("memo.feedback_review", {"identity": draft["id"], "expected_revision": draft["revision"],
                             "proposal_hash": draft["proposal_hash"], "decision": "accept", "confirmed": True})
        assert draft["state"] == "active" and draft["human_confirmed"]
        record["knowledge"] = draft["id"]
        save_json(journal, record)
    if "memory" not in record:
        memory = api.call("memo.memory_save", {"project": record["project"], "scope": "project",
                          "text": "Verify the reported values against the original physical PDF pages.",
                          "memory_id": "memory_" + record["project"][-24:]})
        record["memory"] = memory["id"]
        save_json(journal, record)
    return record
