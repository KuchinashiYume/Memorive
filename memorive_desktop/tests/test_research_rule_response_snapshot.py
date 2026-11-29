"""Ranking metadata, its history and the score must describe the checked response."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from memorive.research.ranking.research_policy import DEFAULT, ResearchPolicy
from memorive.research.ranking.research_rule import refresh, score
from memorive.research.workspace.store import Store, digest


@pytest.mark.parametrize("situation", ["replaced", "missing", "preexisting mismatch"])
def test_crossref_fields_follow_the_bound_response(tmp_path, monkeypatch, situation):
    store = Store(tmp_path / "workspace")
    doi = "10.1234/lesson"
    artifact = {"project": "default", "state": "active", "kind": "source", "id": "article",
                "document_id": "doc", "content_hash": "h", "source_binding": {"source_id": "connector"}}
    with store.tx() as db:
        store.put("artifact", "article", "default", artifact, db=db)
        store.put("connector_document", "connector", "default", {"doi": doi}, db=db)
    policy = ResearchPolicy(store)
    client_root = tmp_path / "metadata"
    path = client_root / "runs" / "fixture" / "requests" / "fixture.response"
    path.parent.mkdir(parents=True)
    def contents(cited, title):
        return json.dumps({"message": {"items": [{"DOI": doi, "is-referenced-by-count": cited,
                                                 "container-title": [title]}]}}).encode("utf-8")
    first, second = contents(17, "Journal A"), contents(982, "Journal B")
    if situation != "missing":
        path.write_bytes(first if situation == "replaced" else second)
    reads = []
    read = Path.read_bytes

    def replace_after_read(file):
        data = read(file)
        if file == path:
            reads.append(data)
            if len(reads) == 1 and situation == "replaced":
                alternate = path.with_suffix(".next")
                alternate.write_bytes(second)
                alternate.replace(path)
        return data

    monkeypatch.setattr(Path, "read_bytes", replace_after_read)
    calls = []
    def fetch(*args, **kwargs):
        calls.append(kwargs["exact_doi"])
        return {"records": [{"identifiers": {"doi": doi}, "bibliographic":
                {"record_type": "journal-article", "published_date": "2001-01-01"}}],
                "request_id": "fixture", "response_sha256": digest(first)}
    client = SimpleNamespace(root=client_root, fetch=fetch)
    refresh(SimpleNamespace(store=store), ["article"], client, [{"provider": "crossref", "enabled": True}],
            policy_config={"rule_enrichment": False})
    saved = store.get("research_rule", "default:doc")
    history, = store.list("research_rule_history", "default")
    expected = {"doi": doi, "doc_type": "journal-article", "year": 2001}
    if situation == "replaced":
        expected.update(cited_by=17, journal="Journal A")
    assert saved["fields"] == history["fields"] == expected
    assert saved["source_hash"] == history["source_hash"] == digest(first)
    with store.read() as db:
        signals = policy.signals(artifact, 0.8, None, DEFAULT, db)
    assert signals["signals"]["Rule"]["value"] == score({"fields": expected})
    assert calls == [doi]
    assert len(reads) == (0 if situation == "missing" else 1)
