"""An analysis asked of a delivered card (v2.10, processing plan analysis_for_card): the user's question, the exact
card and the chunks of the task that delivered them, frozen with a task of its own that runs 06, 07 and 08.

The card's task is never changed: its files, its bindings and its review stay as they were. The new task delivers
its own context pack, analysis and check, and says in its worker_result.json which card they were made from
(version_record), so the library can hang the analysis under that card.

- request(): one inbox item and one dispatch intent per request, both keyed by the request, so a repeat returns
  the first answer; nothing is kept while the analysis model is not ready (readiness()).
- frozen_input(): checks a request against the card's task (the job, its bound card and chunks, their hashes) and
  returns what the new task freezes in its resolved_task_input: the question word for word, the card and chunks
  by job, artifact and hash, where they are bound, and the embedding the card's task used.
- bind_retrieval(): 06 of the new task uses the vectors only when the card's task embedded its chunks with the
  embedding the settings use now; otherwise the card's chunks alone, with the reason kept in the 06 config.
- stage_input(): the worker copies the card and the chunks into the task's own folder, checked against their
  hashes, before the executor runs; the executor reads only these copies.
- version_record(): what the delivered analysis says of itself (worker_result.json, metrics.analysis_versions).
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import re
from typing import Any, Mapping
import uuid

from memorive.documents.workflow.contracts import ANALYSIS_FOR_CARD, CARD_WITH_ANALYSIS, bind_context_profile
from memorive.platform.errors import JobNotFound

INPUT_SCHEMA = "MemoriveCardAnalysisInput-v1"
# The inbox item of such a task (documents/inbox/card_analysis.py): it refers to the card, it holds no file.
ITEM_KIND = "CARD_ANALYSIS"
SOURCE_KIND = "card_analysis"
QUESTION_ORIGIN = "user"
# A question is a sentence or a paragraph; a pasted document is not one.
QUESTION_MAX_CHARACTERS = 4000
# Where the worker puts the checked copies, below the task's core_stages folder.
INPUT_FOLDER = "card_analysis_input"
CARD_FILE = "[Card] card.md"
CHUNKS_FILE = "[Chunks] chunks.jsonl"

_SHA256 = re.compile(r"^[A-Fa-f0-9]{64}$")
_JOB_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,191}$")


class CardAnalysisRefused(ValueError):
    """A request that cannot become a task; the code says why (CARD_ANALYSIS_...)."""


def _sha(value: Any) -> str:
    if not isinstance(value, str) or not _SHA256.fullmatch(value):
        raise CardAnalysisRefused("CARD_ANALYSIS_REFERENCE_INVALID")
    return value.upper()


def _job_id(value: Any) -> str:
    if not isinstance(value, str) or not _JOB_ID.fullmatch(value):
        raise CardAnalysisRefused("CARD_ANALYSIS_REFERENCE_INVALID")
    return value


def question_of(value: Any) -> str:
    """The user's question, kept word for word; empty or longer than a paragraph is refused."""
    if not isinstance(value, str) or not value.strip() or len(value) > QUESTION_MAX_CHARACTERS:
        raise CardAnalysisRefused("CARD_ANALYSIS_QUESTION_INVALID")
    return value


def references(card_ref: Any, source_ref: Any) -> tuple[dict[str, str], dict[str, Any]]:
    """The card and source references of a request in their stored form (upper-case hashes). The chunks belong to
    the task that delivered the card: one paper version, one task."""
    if not isinstance(card_ref, Mapping) or not isinstance(source_ref, Mapping):
        raise CardAnalysisRefused("CARD_ANALYSIS_REFERENCE_INVALID")
    chunks = source_ref.get("chunks_ref")
    if (card_ref.get("artifact_id") != "core-card" or not isinstance(chunks, Mapping)
            or chunks.get("artifact_id") != "core-chunks"):
        raise CardAnalysisRefused("CARD_ANALYSIS_REFERENCE_INVALID")
    card = {"source_sha256": _sha(card_ref.get("source_sha256")), "job_id": _job_id(card_ref.get("job_id")),
            "artifact_id": "core-card", "sha256": _sha(card_ref.get("sha256"))}
    source = {"job_id": _job_id(source_ref.get("job_id")), "source_sha256": _sha(source_ref.get("source_sha256")),
              "chunks_ref": {"artifact_id": "core-chunks", "sha256": _sha(chunks.get("sha256"))}}
    if source["job_id"] != card["job_id"] or source["source_sha256"] != card["source_sha256"]:
        raise CardAnalysisRefused("CARD_ANALYSIS_SOURCE_MISMATCH")
    return card, source


def _read_json(path: Path) -> Mapping[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, Mapping) else {}


def _card_task_embedding(places: Any, job_id: str) -> dict[str, Any] | None:
    """How the card's task embedded its chunks: from its delivery record, or the run summary of tasks whose record
    has no metrics. None when neither says (the analysis then uses the chunks alone)."""
    for record in (_read_json(places.job(job_id) / "worker_result.json").get("metrics"),
                   _read_json(places.job(job_id) / "core_execution_summary.json")):
        if isinstance(record, Mapping) and isinstance(record.get("embedding_enabled"), bool):
            return {"enabled": record["embedding_enabled"], "profile_ref": record.get("embedding_profile_ref")}
    return None


def _bound_file(places: Any, job_id: str, binding: Mapping[str, Any], artifact_id: str) -> Path:
    """The file of one of the card task's products, checked against its bound hash."""
    if places.offline(job_id) is not None:
        raise CardAnalysisRefused("CARD_ANALYSIS_PRODUCTS_OFFLINE")
    path = places.product_file(job_id, str(binding.get("locator") or ""))
    if path is None or not path.is_file():
        raise CardAnalysisRefused("CARD_ANALYSIS_FILE_MISSING:" + artifact_id)
    if hashlib.sha256(path.read_bytes()).hexdigest().upper() != str(binding.get("sha256") or "").upper():
        raise CardAnalysisRefused("CARD_ANALYSIS_FILE_CHANGED:" + artifact_id)
    return path


def _original_state(places: Any, job: Mapping[str, Any], bindings: Mapping[str, Mapping[str, Any]]) -> str:
    """Whether the paper's original could be opened when the analysis was asked: PRESENT, MISSING, CHANGED (held
    in Zotero or Obsidian, now another file) or OFFLINE. The analysis reads the saved chunks either way; the answer
    is only shown with it."""
    job_id = str(job["job_id"])
    held = ((job.get("snapshots") or {}).get("resolved_task_input") or {}).get("content", {}).get("held_elsewhere")
    if held:
        from memorive.documents.storage import external
        state, _path = external.where(held)
        return {external.PRESENT: "PRESENT", external.MISSING: "MISSING"}.get(state, "CHANGED")
    if places.offline(job_id) is not None:
        return "OFFLINE"
    binding = bindings.get("core-source-document")
    path = places.product_file(job_id, str(binding.get("locator") or "")) if binding else None
    return "PRESENT" if path is not None and path.is_file() else "MISSING"


def frozen_input(facade: Any, places: Any, *, card: Mapping[str, Any], source: Mapping[str, Any], question: str,
                 request_key: str) -> dict[str, Any]:
    """What a task asking question of card freezes (resolved_task_input.card_analysis). The request has checked them
    already: card and source as references() gives them, question as question_of() does. Refused with a
    CARD_ANALYSIS_ code when the card's task did not deliver that card and those chunks, or their files are not
    where and what it recorded."""
    try:
        job = facade.get_job(card["job_id"])
    except JobNotFound as error:
        # Only a task the job store does not have; a store that cannot be read is the service's error, not a card to
        # make again.
        raise CardAnalysisRefused("CARD_ANALYSIS_CARD_TASK_NOT_FOUND") from error
    if (job.get("request") or {}).get("job_type") != "memorive-core":
        raise CardAnalysisRefused("CARD_ANALYSIS_CARD_TASK_NOT_FOUND")
    input_sha256 = str(((job.get("request") or {}).get("input_hashes") or {}).get("input") or "").upper()
    if input_sha256 != card["source_sha256"]:
        raise CardAnalysisRefused("CARD_ANALYSIS_SOURCE_MISMATCH")
    bindings = {str(row.get("artifact_id")): row for row in job.get("artifact_bindings") or []
                if isinstance(row, Mapping)}
    if "core-card" not in bindings:
        raise CardAnalysisRefused("CARD_ANALYSIS_CARD_NOT_DELIVERED")
    if str(bindings["core-card"].get("sha256") or "").upper() != card["sha256"]:
        raise CardAnalysisRefused("CARD_ANALYSIS_CARD_CHANGED")
    if "core-chunks" not in bindings:
        raise CardAnalysisRefused("CARD_ANALYSIS_CHUNKS_MISSING")
    if str(bindings["core-chunks"].get("sha256") or "").upper() != source["chunks_ref"]["sha256"]:
        raise CardAnalysisRefused("CARD_ANALYSIS_CHUNKS_CHANGED")
    for artifact_id in ("core-card", "core-chunks"):
        _bound_file(places, card["job_id"], bindings[artifact_id], artifact_id)
    resolved = ((job.get("snapshots") or {}).get("resolved_task_input") or {}).get("content", {})
    return {
        "schema_version": INPUT_SCHEMA,
        "request_key": request_key,
        "user_question": question,
        "question_origin": QUESTION_ORIGIN,
        "card_ref": card,
        "source_ref": source,
        "locators": {artifact_id: str(bindings[artifact_id]["locator"]) for artifact_id in ("core-card", "core-chunks")},
        "display_name": str(resolved.get("display_name") or card["job_id"]) if isinstance(resolved, Mapping) else card["job_id"],
        "card_task_embedding": _card_task_embedding(places, card["job_id"]),
        "original_at_request": _original_state(places, job, bindings),
    }


def bind_retrieval(snapshot: Mapping[str, Any], frozen: Mapping[str, Any]) -> dict[str, Any]:
    """The workflow snapshot (plan analysis_for_card) bound to the card: 06 keeps the vectors only when the card's
    task embedded its chunks with the embedding chosen now, so the question and the stored vectors share one
    space; otherwise 06 reads the card's chunks, and source_chunks_reason says why. 06 checks again that the
    vector store holds exactly these chunks before it uses them (executor.py)."""
    bound = deepcopy(dict(snapshot))
    nodes = bound["workflow_config"]["nodes"]
    embedding, used = nodes["02_CHUNK_EMBEDDING"], frozen.get("card_task_embedding")
    if not embedding.get("enabled"):
        reason = "EMBEDDING_OFF"
    elif bound.get("embedding_status") != "READY":
        reason = "EMBEDDING_UNAVAILABLE"
    elif not used:
        reason = "CARD_TASK_EMBEDDING_UNKNOWN"
    elif not used.get("enabled"):
        reason = "CARD_TASK_NOT_EMBEDDED"
    elif used.get("profile_ref") != embedding.get("profile_ref"):
        reason = "EMBEDDING_MODEL_CHANGED"
    else:
        reason = None
    if reason is not None:
        bind_context_profile(nodes["06_CONTEXT_PACK"], embedding, source_only=True)
        nodes["06_CONTEXT_PACK"]["source_chunks_reason"] = reason
    return bound


def readiness(provider: Any) -> dict[str, Any]:
    """Whether an analysis can be asked now and, if not, which step stops it and why: {node_id, reason_code} with
    MODEL_NOT_CONFIGURED or MODEL_CREDENTIAL_MISSING for 07, and for 08 when it is on (workflow_mapping.py). The
    models of the card steps do not count. analysis_on: whether the analysis step (07) is on in the workflow
    settings, which new tasks follow; the desktop offers a question only then (the author's choice of 2026-12-06),
    a request is not refused for it. Reads the settings only: no task, no model call."""
    snapshot = provider(ANALYSIS_FOR_CARD)
    return {"ready": snapshot.get("configuration_ready") is True,
            "blockers": deepcopy(list(snapshot.get("readiness_reasons") or [])),
            "analysis_on": provider()["workflow_definition"]["processing_plan"]["kind"] == CARD_WITH_ANALYSIS}


def _receipt(item: Mapping[str, Any], intent: Mapping[str, Any], *, replayed: bool) -> dict[str, Any]:
    return {"schema_version": "MemoriveCardAnalysisRequestReceipt-v1", "status": "QUEUED", "replayed": replayed,
            "request_key": item["request_key"], "item_id": item["item_id"], "intent_id": intent["intent_id"],
            # The task's own id once the worker has started it; until then the item tells how it goes.
            "job_id": item.get("job_id") or None}


def request(inbox: Any, facade: Any, places: Any, provider: Any, *, request_key: str, card_ref: Any,
            source_ref: Any, user_question: Any) -> dict[str, Any]:
    """Queue the question user_question about the delivered card card_ref, its chunks named by source_ref, as an
    inbox item (kind CARD_ANALYSIS: it refers to the card and holds no file) and a dispatch intent with the frozen
    input and workflow. request_key is the caller's namespace and request id (the desktop's, or an agent
    connection's); the same key with the same card and question returns the first answer whatever changed since,
    with another card or question it is refused (CARD_ANALYSIS_REQUEST_CONFLICT). Asking again is a new key, a
    new task and a new analysis version. While 07 (or an enabled 08) has no usable model the answer is NOT_READY
    with readiness() and nothing is kept. A request the card's task cannot serve raises CardAnalysisRefused."""
    from memorive.documents.inbox.contracts import CONTRACT_REVISION, InboxError, canonical_sha256, utc_now
    if not isinstance(request_key, str) or not 0 < len(request_key) <= 300:
        raise CardAnalysisRefused("CARD_ANALYSIS_REQUEST_INVALID")
    question = question_of(user_question)
    card, source = references(card_ref, source_ref)
    fingerprint = canonical_sha256({"card_ref": card, "source_ref": source, "user_question": question})
    digest = hashlib.sha256(request_key.encode("utf-8")).hexdigest()
    item_id, batch_id, key = f"inbox_analysis_{digest[:20]}", f"batch_analysis_{digest[:20]}", f"card-analysis:{digest[:40]}"
    store = inbox.store
    # Only a record that is not there counts as missing; one that cannot be read stops the request with its own code,
    # before anything is looked up or written over it.
    try:
        item = store.read_item(item_id)
    except InboxError as error:
        if error.code != "INBOX_ITEM_NOT_FOUND":
            raise
        item = None
    if item is not None:
        if item.get("request_sha256") != fingerprint:
            raise CardAnalysisRefused("CARD_ANALYSIS_REQUEST_CONFLICT")
        try:
            intent = store.read_intent(key)
        except InboxError as error:
            if error.code != "INBOX_DISPATCH_INTENT_NOT_FOUND":
                raise
        else:
            return _receipt(item, intent, replayed=True)
        # Stopped between the item and its intent: the intent is written now.
    frozen = frozen_input(facade, places, card=card, source=source, question=question, request_key=request_key)
    snapshot = bind_retrieval(provider(ANALYSIS_FOR_CARD), frozen)
    if snapshot.get("configuration_ready") is not True:
        if item is not None and item["state"] == "QUEUED" and not item.get("job_id"):
            # Stopped earlier between its item and its intent: nothing can run it now, so it waits as an error, not
            # as queued; asking again once the models are ready writes its intent and queues it.
            store.update_item(item_id, "CARD_ANALYSIS_NOT_READY", lambda row: row.update(
                state="ERROR", display_state="异常", error={
                    "schema_version": "InboxFileError-v1", "code": "CARD_ANALYSIS_NOT_READY", "retryable": True,
                    "scope": "FILE", "global_capability_block": False}))
        return {"schema_version": "MemoriveCardAnalysisRequestReceipt-v1", "status": "NOT_READY", "replayed": False,
                "request_key": request_key, "item_id": None, "intent_id": None, "job_id": None,
                "readiness": {"ready": False, "blockers": deepcopy(list(snapshot.get("readiness_reasons") or []))}}
    now = utc_now()
    store.create_or_get_batch({"schema_version": "InboxImportBatch-v1", "batch_id": batch_id, "request_id": key,
                               "request_sha256": fingerprint, "source_kind": SOURCE_KIND, "state": "COMPLETE",
                               "item_ids": [item_id], "created_at": now, "updated_at": now})
    item, _ = store.create_or_get_item({
        "schema_version": "InboxItem-v1", "item_id": item_id, "batch_id": batch_id,
        "item_kind": ITEM_KIND, "source_kind": SOURCE_KIND, "source_name": frozen["display_name"],
        "request_key": request_key, "request_sha256": fingerprint,
        "card_ref": deepcopy(card), "user_question": question,
        "job_id": "", "state": "QUEUED", "display_state": "已排队",
        # The paper's hash: its tasks run one at a time (the worker's same-paper rule). No file of it is held.
        "content_sha256": card["source_sha256"], "bound_locator": None, "bytes": 0, "extension": None,
        "source_identity": None, "workload": {"kind": "ANALYSIS", "label": "分析", "value": 1},
        "starred": False, "newly_imported": False, "error": None, "dispatch_attempt": 0, "version": 1,
        "created_at": now, "updated_at": now,
    })
    if item["state"] == "ERROR" and not item.get("job_id"):
        # Stopped between its item and its intent, and marked as an error since (asked again while the models were not
        # ready, or by the inbox's recover when the service started). Queued before its intent is written: a worker
        # taking the intent binds its task only to a queued item. A stop in between leaves a queued item without an
        # intent, which the inbox's recover marks again.
        item = store.update_item(item_id, "CARD_ANALYSIS_REQUEST_COMPLETED", lambda row: row.update(
            state="QUEUED", display_state="已排队", error=None))
    params = {"contract_revision": CONTRACT_REVISION, "item_id": item_id, "batch_id": batch_id,
              "content_sha256": card["source_sha256"], "bound_locator": None, "bytes": 0,
              "effect": "START_JOB_INTENT", "production_ingestion_performed": False,
              "workflow_snapshot": snapshot, "card_analysis": frozen}
    params_sha = canonical_sha256(params)
    intent, _ = store.enqueue_intent({
        "schema_version": "InboxDispatchIntent-v1",
        "intent_id": "intent_" + hashlib.sha256(f"{key}\0{params_sha}".encode("utf-8")).hexdigest()[:24],
        "item_id": item_id, "idempotency_key": key, "params": params, "params_sha256": params_sha,
        "state": "PENDING", "created_at": now, "updated_at": now, "provider_calls": 0, "external_model_calls": 0,
    })
    return _receipt(item, intent, replayed=False)


def _copy_checked(source: Path, destination: Path, sha256: str, artifact_id: str) -> None:
    payload = source.read_bytes()
    if hashlib.sha256(payload).hexdigest().upper() != sha256:
        raise ValueError("Core_CARD_ANALYSIS_FILE_CHANGED:" + artifact_id)
    temporary = destination.parent / f".{destination.name}.{uuid.uuid4().hex}.tmp"
    temporary.write_bytes(payload)
    os.replace(temporary, destination)


def stage_input(places: Any, frozen: Mapping[str, Any], stage_root: Path) -> Path:
    """Copy the card and the chunks the task was frozen with into stage_root/card_analysis_input, each checked
    against its frozen hash, and return that folder. A card task whose products are offline, missing or changed
    stops the task at its first step with the reason (Core_CARD_ANALYSIS_...); nothing is read from elsewhere."""
    folder = stage_root / INPUT_FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    job_id = frozen["card_ref"]["job_id"]
    wanted = (("core-card", frozen["card_ref"]["sha256"], CARD_FILE),
              ("core-chunks", frozen["source_ref"]["chunks_ref"]["sha256"], CHUNKS_FILE))
    for artifact_id, sha256, name in wanted:
        destination = folder / name
        if destination.is_file() and hashlib.sha256(destination.read_bytes()).hexdigest().upper() == sha256:
            continue
        if places.offline(job_id) is not None:
            raise ValueError("Core_CARD_ANALYSIS_PRODUCTS_OFFLINE")
        path = places.product_file(job_id, frozen["locators"][artifact_id])
        if path is None or not path.is_file():
            raise ValueError("Core_CARD_ANALYSIS_FILE_MISSING:" + artifact_id)
        _copy_checked(path, destination, sha256, artifact_id)
    return folder


def source_scope(pack: Any, summary: Mapping[str, Any], frozen: Mapping[str, Any],
                 judgment: Mapping[str, Any]) -> dict[str, Any]:
    """What the analysis actually read: the blocks 07 was sent (with their member chunks, section and pages), what
    06 found and left out, and the chunks 08 checked. The full block list is in the context pack."""
    sent = []
    for block in pack.blocks:
        source = block.source or {}
        sent.append({"chunk_id": source.get("chunk_id"),
                     "member_chunk_ids": list(block.member_chunk_ids or (source.get("chunk_id"),)),
                     "section_path": block.section_path, "page_start": block.page_start,
                     "page_end": block.page_end,
                     "content_sha256": hashlib.sha256(str(block.content).encode("utf-8")).hexdigest().upper()})
    # The first check traces each claim to the chunks it cites; the combined check after a revision to its block.
    trace = {row.get("i"): row for row in judgment.get("trace") or [] if isinstance(row, Mapping)}
    checked = set()
    for ruling in judgment.get("rulings") or []:
        if isinstance(ruling, Mapping) and ruling.get("gpt_sent") is True:
            row = trace.get(ruling.get("i")) or {}
            checked.update(row.get("cited_chunk_ids") or ([row["chunk_id"]] if row.get("chunk_id") else []))
    checked = sorted(checked)
    return {
        "source_ref": deepcopy(dict(frozen["source_ref"])),
        "basis": "SAVED_CHUNKS",
        "original_at_request": frozen.get("original_at_request"),
        "retrieval": summary.get("retrieval"),
        "source_chunks_reason": summary.get("source_chunks_reason"),
        "chunk_count": summary.get("chunk_count"),
        "sent_blocks": sent,
        "truncated": summary.get("truncated"),
        "dropped_evidence_block_count": summary.get("dropped_evidence_block_count"),
        "dropped_reason_counts": deepcopy(summary.get("dropped_reason_counts")),
        "checked_chunk_ids": checked,
    }


def version_record(*, job_id: str, frozen: Mapping[str, Any], products: Mapping[str, Any], check: Mapping[str, Any],
                   output_language: str, scope: Mapping[str, Any]) -> dict[str, Any]:
    """The analysis this task delivered, as worker_result.json keeps it in metrics.analysis_versions. Its identity
    is the job and the hash: two runs with the same text are two versions, each reviewed on its own."""
    return {
        "job_id": job_id,
        "artifact_id": "core-analysis",
        "sha256": products["core-analysis"].sha256,
        "based_on_card": deepcopy(dict(frozen["card_ref"])),
        "user_question": frozen["user_question"],
        "question_origin": frozen["question_origin"],
        "output_language": output_language,
        "context_ref": {"artifact_id": "core-context-pack", "sha256": products["core-context-pack"].sha256},
        "judgment_ref": {"artifact_id": "core-judgment-review", "sha256": products["core-judgment-review"].sha256},
        "human_review_ref": {"artifact_id": "core-human-review", "sha256": products["core-human-review"].sha256},
        "checks": {"08_JUDGMENT_CROSS_CHECK": deepcopy(dict(check))},
        "source_scope": deepcopy(dict(scope)),
    }


__all__ = ["CardAnalysisRefused", "ITEM_KIND", "SOURCE_KIND", "bind_retrieval", "frozen_input", "question_of",
           "readiness", "references", "request", "source_scope", "stage_input", "version_record"]
