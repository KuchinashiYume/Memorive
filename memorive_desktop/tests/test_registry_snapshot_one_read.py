"""The snapshot envelope, validation and decoded payload refer to the same bytes."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path

import pytest

from memorive.documents.registry import ArtifactRegistry, build_envelope
from memorive.documents.registry.errors import ArtifactConflictError
from memorive.documents.registry.snapshots import build_registry_snapshot_envelope, verify_registry_snapshot


STAMP = "2026-01-01T00:00:00Z"


def registry_with_event(tmp_path):
    registry = ArtifactRegistry(tmp_path / "registry", corruption_evidence_root=tmp_path / "evidence")
    env = build_envelope(artifact_id="art_" + "1" * 32, artifact_type="card",
                         content_hash="a" * 64, locator_path="card.json", registered_at=STAMP,
                         legacy_import=False, evidence_refs=["synthetic"])
    assert registry.register(env) == "appended"
    return registry


def swap_after_close(monkeypatch, target, watched_mode, replacement):
    original_open = Path.open
    switched = []
    def opening(path, mode="r", *args, **kwargs):
        stream = original_open(path, mode, *args, **kwargs)
        if path != target or mode != watched_mode or switched:
            return stream
        @contextmanager
        def switching():
            with stream as handle:
                yield handle
            with original_open(path, "wb") as handle:
                handle.write(replacement)
            switched.append(path)
        return switching()
    monkeypatch.setattr(Path, "open", opening)
    return switched


def build(registry, target):
    return build_registry_snapshot_envelope(registry, target, captured_at=STAMP,
                                            registered_at=STAMP, run_ref="synthetic-run")


def test_verifier_returns_the_payload_it_hashed(tmp_path, monkeypatch):
    registry = registry_with_event(tmp_path)
    target = tmp_path / "snapshot.json"
    envelope, original = build(registry, target)
    alternate = dict(original, snapshot_id="snapshot_" + "b" * 32)
    switched = swap_after_close(monkeypatch, target, "rb", json.dumps(alternate).encode())
    assert verify_registry_snapshot(registry, envelope) == original
    assert switched == [target]
    with pytest.raises(ArtifactConflictError, match="Artifact bytes changed"):
        verify_registry_snapshot(registry, envelope)


def test_builder_certifies_the_payload_it_wrote(tmp_path, monkeypatch):
    registry = registry_with_event(tmp_path)
    target = tmp_path / "snapshot.json"
    switched = swap_after_close(monkeypatch, target, "xb", b"alternate\n")
    envelope, payload = build(registry, target)
    original = (json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode()
    assert switched == [target]
    assert envelope["content_hash"]["value"] == hashlib.sha256(original).hexdigest()
    with pytest.raises(ArtifactConflictError, match="Artifact bytes changed"):
        verify_registry_snapshot(registry, envelope)
