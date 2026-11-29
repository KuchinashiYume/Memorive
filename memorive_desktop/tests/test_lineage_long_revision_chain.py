"""An append-only lineage ledger can outgrow the interpreter call stack."""
import pytest

from memorive.platform.jcs import typed_payload_hash
from memorive.research.knowledge_feedback.lineage import build_lineage_ledger, validate_lineage_ledger


@pytest.mark.parametrize("count, cycle", [(1400, False), (1400, True), (8, False), (8, True)])
def test_ledger_walk(count, cycle):
    descriptor = typed_payload_hash({"fixture": "lineage chain"})
    names = [f"note-{i:05d}" for i in range(count)]
    entries = []
    for i, name in enumerate(names):
        next_ref = names[i+1] if i+1 < count else names[-3] if cycle else None
        entries.append({"node_ref": name, "revision": count-i, "content_hash": descriptor,
                        "parent_refs": [], "supersedes_ref": next_ref,
                        "ingest_key": "ingest-" + name, "status": "candidate"})
    ledger = build_lineage_ledger(ledger_id="fixture", entries=entries[::-1], allowed_external_refs=[])
    assert ledger["valid"] is (not cycle)
    assert ledger["cycle_paths"] == ([names[-3:] + [names[-3]]] if cycle else [])
    assert ledger["entries"] == entries and validate_lineage_ledger(ledger) == ledger
