"""A derived product may sort before the source it references."""
from hashlib import sha256
import sqlite3

import pytest

from memorive.documents.registry import ArtifactRegistry, build_envelope, parent_link
from memorive.documents.registry.query_projection import QueryProjectionBuilder, RegistryQueryService


STAMP = "2026-01-01T00:00:00Z"


@pytest.mark.parametrize("parent_digit,child_digit", [("f", "1"), ("1", "f")])
def test_projection_build_and_query_are_independent_of_id_order(tmp_path, parent_digit, child_digit):
    registry = ArtifactRegistry(tmp_path / "registry", clock=lambda: STAMP)
    def entry(digit, parents=()):
        path = tmp_path / digit
        data = digit.encode("ascii")
        path.write_bytes(data)
        envelope = build_envelope(artifact_id="art_"+digit*32, artifact_type="sample",
            content_hash=sha256(data).hexdigest(), locator_path=path, registered_at=STAMP,
            legacy_import=False, parent_artifacts=parents, evidence_refs=["synthetic source"])
        registry.register(envelope)
        return envelope
    parent = entry(parent_digit)
    link = parent_link(parent_artifact_id=parent["artifact_id"], parent_content_hash=parent["content_hash"]["value"],
                       relation="derived", evidence_kind="test", source_field="input", evidence_ref="fixture")
    child = entry(child_digit, [link])
    target = tmp_path / "projection.sqlite3"
    builder = QueryProjectionBuilder(allowed_projection_root=tmp_path)
    receipt = builder.build(registry, target)
    assert receipt["row_counts"]["parent_links"] == 1
    assert builder.verify(registry, target)["fresh"]
    graph = RegistryQueryService(registry, target).trace_lineage(child["artifact_id"])
    assert {n["artifact_id"] for n in graph["nodes"]} == {child["artifact_id"], parent["artifact_id"]}
    assert graph["edges"] == [{"child_artifact_id": child["artifact_id"], "parent_artifact_id": parent["artifact_id"],
                              "relation": "derived"}]
    published = target.read_bytes()
    year_file = registry.root / "2026.jsonl"
    parent_line, child_line = year_file.read_bytes().splitlines(keepends=True)
    year_file.write_bytes(child_line)
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        builder.build(registry, target)
    assert target.read_bytes() == published
