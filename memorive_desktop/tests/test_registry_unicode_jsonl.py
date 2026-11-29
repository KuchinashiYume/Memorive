"""Unicode paragraph and next-line characters inside JSON strings survive all registry readers."""
import pytest

from memorive.documents.registry import ArtifactRegistry, build_envelope
from memorive.documents.registry.errors import CorruptRegistryError
from memorive.documents.registry.migration import MigrationPreflightError, read_registry_events_without_side_effects
from memorive.documents.registry.registry import ArtifactRegistry as LegacyRegistry
from memorive.documents.registry.schema import build_envelope as legacy_envelope


REGISTRIES = [(ArtifactRegistry, build_envelope), (LegacyRegistry, legacy_envelope)]


def register(registry, factory, title, digit):
    value = factory(artifact_id="art_" + digit * 32, artifact_type="document",
                    content_hash="a" * 64, locator_path="synthetic/source.md",
                    registered_at="2026-01-01T01:00:00Z", legacy_import=False,
                    evidence_refs=["test:source"], metadata={"title": title})
    assert registry.register(value) == "appended"
    return value


@pytest.mark.parametrize("version", [0, 1])
@pytest.mark.parametrize("reader", ["native", "current", "migration"])
def test_round_trip_unicode_text(tmp_path, version, reader):
    cls, factory = REGISTRIES[version]
    registry = cls(tmp_path / "registry", corruption_evidence_root=tmp_path / "evidence")
    title = "first\u2028second\u2029third\u0085last"
    value = register(registry, factory, title, "1")
    path = registry.root / "2026.jsonl"
    original = path.read_bytes()
    assert title.encode() in original and original.count(b"\n") == 1
    if reader == "migration":
        rows = read_registry_events_without_side_effects(registry.root)
    else:
        rows = (registry if reader == "native" else ArtifactRegistry(registry.root, corruption_evidence_root=tmp_path / "evidence")).read_events()
    assert rows[0]["payload"] == value
    assert path.read_bytes() == original
    assert not (tmp_path / "evidence").exists()


@pytest.mark.parametrize("separator", [b"\n", b"\r\n", b"\r"])
def test_existing_physical_record_separators_and_blank_line_diagnostic(tmp_path, separator):
    registry = ArtifactRegistry(tmp_path, corruption_evidence_root=tmp_path / "evidence")
    left = register(registry, build_envelope, "left", "1")
    right = register(registry, build_envelope, "right", "2")
    path = tmp_path / "2026.jsonl"
    records = path.read_bytes().splitlines()
    path.write_bytes(separator.join(records) + b"\n")
    assert [row["payload"] for row in registry.read_events()] == [left, right]
    assert len(read_registry_events_without_side_effects(tmp_path)) == 2
    path.write_bytes(records[0] + separator + b"\n\n" + records[1] + b"\n")
    with pytest.raises(CorruptRegistryError, match="line 2"):
        registry.read_events()
    with pytest.raises(MigrationPreflightError, match="2026.jsonl:2"):
        read_registry_events_without_side_effects(tmp_path)
