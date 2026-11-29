"""Literal filesystem names must reach SQLite intact for read-only verification and queries."""
from hashlib import sha256

import pytest

from memorive.documents.registry import ArtifactRegistry, build_envelope
from memorive.documents.registry.query_projection import QueryProjectionBuilder, RegistryQueryService


@pytest.mark.parametrize("folder", ["plain", "notes #2", "literal%20name", "日本語"])
def test_query_build_then_reopen_literal_projection_path(tmp_path, folder):
    registry = ArtifactRegistry(tmp_path / "registry")
    data_path = tmp_path / "sample"
    data_path.write_bytes(b"sample")
    entry = build_envelope(artifact_id="art_" + "2" * 32, artifact_type="note",
                           content_hash=sha256(b"sample").hexdigest(), locator_path=data_path,
                           registered_at="2026-01-01T00:00:00Z", legacy_import=False,
                           evidence_refs=["synthetic:input"])
    registry.register(entry)
    projection = tmp_path / folder / "index.sqlite"
    builder = QueryProjectionBuilder(allowed_projection_root=tmp_path)
    builder.build(registry, projection)
    before = projection.read_bytes()
    assert builder.verify(registry, projection)["fresh"]
    result = RegistryQueryService(registry, projection).find_artifacts({"artifact_type": "note"})
    assert [r["artifact_id"] for r in result["rows"]] == [entry["artifact_id"]]
    assert projection.read_bytes() == before
