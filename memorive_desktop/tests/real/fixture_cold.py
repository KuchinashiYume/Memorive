"""Open a verified fixture copy through the desktop service and both vector readers."""
from __future__ import annotations

import os
from pathlib import Path
import socket
import sys
from unittest.mock import patch

from fixture_files import digest
from fixture_processing import product, read_json, save_json


def model_receipts(work):
    ledger = work / "state/profile/model_validation/model_call_ledger"
    return {p.relative_to(ledger).as_posix(): digest(p) for p in ledger.rglob("*.json")}


def check_vectors(work, documents):
    import chromadb
    import numpy as np
    from memorive.documents.processing import chunk_vectors
    from memorive.documents.processing.chroma_durability import inspect_chroma_restart_durability
    from memorive.documents.processing.config import COLLECTION

    vector_file, = (work / "state").rglob("chunk_vectors.sqlite3")
    store_file, = (work / "state").rglob("chroma.sqlite3")
    state = inspect_chroma_restart_durability(root=store_file.parent)
    assert state["status"] == "READY", state["status"]
    client = chromadb.PersistentClient(path=str(store_file.parent))
    try:
        collection = client.get_collection(COLLECTION["sandbox"], embedding_function=None)
        result = {}
        for row in documents:
            paper_id = row["paper_id"]
            text, vectors = chunk_vectors.of_paper(vector_file, paper_id)
            assert len(text) and len(text) == len(vectors) and np.isfinite(vectors).all()
            stored = collection.get(where={"paper_id": paper_id}, include=[])
            assert len(set(stored["ids"])) == len(text)
            hits = collection.query(query_embeddings=[vectors[0].astype(float).tolist()], n_results=1,
                                    where={"paper_id": paper_id}, include=["distances"])
            assert hits["ids"][0][0] in set(stored["ids"])
            result[paper_id] = {"chunks": len(text), "dimensions": int(vectors.shape[1]), "hit": hits["ids"][0][0]}
        return result
    finally:
        client.close()


def located_source(api, artifact_id):
    """Read the PDF the library action hands to Explorer. The test window opens nothing, so the path is taken
    where the window's methods open things (SystemOpenMixin._show_in_explorer)."""
    selected = []
    def select(path, *, select=False):
        assert select
        selected.append(Path(path).resolve(strict=True))
        return os.getpid()
    with patch.object(api, "_show_in_explorer", select):
        result = api.locate_library_core_source(artifact_id)
    assert result["selected_controlled_core_source"] and len(selected) == 1
    return selected[0]


def readback(work, desktop):
    from memorive.platform.windows_paths import plain_path
    root = plain_path(work.resolve())
    catalog = read_json(work / "catalog.json")
    recorded = model_receipts(work)
    with product(work, desktop) as api:
        state = api.call("memo.state", {"project": catalog["research"]["project"]})
        assert any(p["name"] == catalog["research"]["project_name"] for p in state["projects"])
        sources = []
        for doc in catalog["papers"]:
            seen = []
            def open_file(path, verb=None):
                target = Path(path).resolve(strict=True)
                assert plain_path(target).is_relative_to(root) and verb == "open", target
                seen.append(digest(target))
            source = located_source(api, doc["card_id"])
            assert plain_path(source).is_relative_to(root) and digest(source) == doc["sha256"]
            with patch.object(api, "_open_externally", open_file):
                api.open_library_core_artifact(doc["card_id"])
            assert seen == [doc["card_hash"]], doc["paper_id"]
            sources.append({"job": doc["job"], "original": digest(source), "card": seen[0]})
        reports = catalog["reports"]
        for row in reports["reports"]:
            actual = api.call("review.report", {"report_id": row["id"]})
            assert actual["report"]["report_sha256"] == row["sha256"]
            if reports["note"] and reports["note"]["report_id"] == row["id"]:
                assert reports["note"] in actual["dispositions"]
        session = catalog["session"]
        # The CLI archive is a separate source directory, supplied again under the copy's root.
        # Refresh its index through the same action the sessions page uses.
        api.call("sessions.refresh", {})
        messages = api.call("sessions.get", {"local_projection_id": session["projection"]})["messages"]
        assert len(messages) == session["message_count"]
        saved = api.call("library.refinement_review", {"draft_id": session["draft"]})
        assert saved["edits"]["0"]["text"] == session["edit"]
        from fixture_inventory import inventory
        page_inventory = inventory(api, catalog)
        answers = []
        for entry in catalog["research"]["questions"].values():
            thread = api.call("memo.thread_get", {"thread_id": entry["thread"]})
            message = next(m for m in thread["messages"] if m["id"] == entry["answer_id"])
            assert message["text"] == entry["text"]
            for ref in entry["citations"]:
                live = api.call("memo.read_evidence", {"project": catalog["research"]["project"],
                               "evidence_id": ref["id"], "expected_hash": ref["content_hash"]})
                assert live["chunk_hash"] == ref["chunk_hash"] and live["text"].strip()
                opened = []  # the answer names no file; viewed outside, the excerpt opens the copy's own
                with patch.object(api, "_open_externally", opened.append):
                    api.memo_open_evidence({"project": catalog["research"]["project"], "evidence_id": ref["id"],
                                            "expected_hash": ref["content_hash"]})
                assert "path" not in live and plain_path(Path(opened[0]).resolve()).is_relative_to(root), opened
            answers.append(entry["answer_id"])
    vectors = check_vectors(work, catalog["papers"])
    current = model_receipts(work)
    assert recorded == current, "model-call ledger changed while reopening the copy"
    return {"project": catalog["research"]["project"], "opened": sources, "vectors": vectors,
            "answers": answers, "model_requests_added": 0, "inventory": page_inventory}


if __name__ == "__main__":
    assert os.environ["MEMORIVE_TEST_COLD_OPEN"] == "1"
    # Prove this interpreter cannot reach an otherwise permitted loopback model port.
    port = int(os.environ["MEMORIVE_TEST_MODEL_PORTS"].split(",")[0])
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            raise AssertionError("the fixture reader can reach the configured inference endpoint")
    except OSError as exc:
        assert "model endpoint unavailable" in str(exc), str(exc)
    copy, desktop, output = map(Path, sys.argv[1:4])
    sys.path.insert(0, str(desktop / "source"))
    sys.path.insert(0, str(desktop / "product/desktop"))
    save_json(output, readback(copy, desktop))
