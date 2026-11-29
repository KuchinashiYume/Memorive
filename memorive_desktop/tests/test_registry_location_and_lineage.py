"""Location and parentage are separate projections over the same immutable event log."""
from pathlib import Path

import pytest

from memorive.documents.registry import (
    ArtifactRegistry, build_envelope, parent_link, sha256_file, unresolved_requirement,
)
from memorive.documents.registry.migration import _artifact_maps, read_registry_events_without_side_effects


STAMP = "2026-01-01T00:00:00Z"


@pytest.mark.parametrize("move_first", [True, False])
def test_effective_location_survives_lineage_resolution(tmp_path, move_first):
    registry = ArtifactRegistry(tmp_path / "registry", clock=lambda: STAMP)
    parent = tmp_path / "source"
    child = tmp_path / "derived"
    moved = tmp_path / "new-folder" / child.name
    moved.parent.mkdir()
    parent.write_bytes(b"source")
    child.write_bytes(b"product")
    request = unresolved_requirement("source", "PENDING", evidence_refs=["test:lookup"])
    def register(path, number, unresolved):
        value = build_envelope(artifact_id="art_"+str(number)*32, artifact_type="document",
            content_hash=sha256_file(path), locator_path=path, registered_at=STAMP, legacy_import=False,
            evidence_refs=["test:register"], unresolved_parent_requirements=unresolved)
        registry.register(value)
        return value

    p = register(parent, 1, [])
    c = register(child, 2, [request])
    artifact_id = c["artifact_id"]
    link = parent_link(parent_artifact_id=p["artifact_id"], parent_content_hash=p["content_hash"]["value"],
                       relation="source", evidence_kind="observed", source_field="input", evidence_ref="test:parent")

    def relocate():
        child.replace(moved)
        assert registry.append_artifact_location_event(artifact_id, new_path=moved, evidence_refs=["test:moved"]) == "appended"

    def resolve_parent():
        assert registry.append_lineage_resolution(artifact_id, parent_artifacts=[link], resolved_requirements=["source"],
                                                  evidence_refs=["test:located"]) == "appended"

    if move_first:
        relocate()
        resolve_parent()
    else:
        resolve_parent()
        relocate()
    opened = ArtifactRegistry(tmp_path / "registry")
    assert opened.get(artifact_id, effective=False) == c
    current = opened.get(artifact_id)
    assert current["parent_artifacts"] == [link]
    assert Path(current["locator"]["path"]) == moved
    assert opened.audit_integrity() == []
    base, effective = _artifact_maps(read_registry_events_without_side_effects(opened.root))
    assert base[artifact_id] == c
    assert effective[artifact_id] == current
