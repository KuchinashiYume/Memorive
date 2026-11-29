"""A registered adapter keeps and hashes the very same canonical representation."""
import hashlib
import json

import pytest

from memorive.models.gateway.execution_core import contracts
from memorive.models.gateway.execution_core.registry import AdapterRegistry


def test_registration_observations_and_canonicalization_count(monkeypatch, record_property):
    schema = {"$defs": {"AdapterManifest": {"type": "object"}}}
    registry = AdapterRegistry(schema)
    dumps = json.dumps
    encoded_inputs = []
    transcript = []

    def observe(value, **options):
        if isinstance(value, dict) and value.get("object_type") == "AdapterManifest":
            encoded_inputs.append(value)
        return dumps(value, **options)

    def attempt(action):
        try:
            result = action()
        except ValueError as exc:
            return [type(exc).__name__, exc.code, str(exc)]
        return [type(result).__name__, result.adapter_id, result.manifest_sha256]

    monkeypatch.setattr(contracts.json, "dumps", observe)
    registrations = []
    for name, rev, enabled, stale in [("z", "v0", True, False), ("a", "v1", False, False), ("a", "v0", True, True)]:
        manifest = {"object_type": "AdapterManifest", "revision": rev, "adapter_id": name,
                    "extensions": {"原样": [None, "", 0, {"b": 1, "a": 2}]}}
        expected = dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
        digest = hashlib.sha256(expected).hexdigest().upper()
        start = len(encoded_inputs)
        record = registry.register(manifest, enabled=enabled, stale=stale)
        # One serialization of the original protects against caller mutations. Count the
        # serializations of the separate, validated dict that is retained in the record.
        registrations.append(sum(obj is not manifest for obj in encoded_inputs[start:]))
        assert record._manifest_bytes == expected and record.manifest_sha256 == digest
        assert (record.enabled, record.stale) == (enabled, stale)
        manifest["extensions"].clear()
        detached = record.manifest
        detached["extensions"].clear()
        assert record.manifest == json.loads(expected)
        transcript.append([name, rev, enabled, stale, expected.hex(), digest])
        transcript.append(attempt(lambda: registry.resolve(name, rev, digest.lower())))
        transcript.append(attempt(lambda: registry.register(record.manifest, enabled=enabled)))
    for malformed in [None, {}, {"object_type": "other"}, {"object_type": "AdapterManifest", "adapter_id": ""},
                      {"object_type": "AdapterManifest", "adapter_id": "x", "revision": None},
                      {"object_type": "AdapterManifest", "value": float("nan")}]:
        transcript.append(attempt(lambda: registry.register(malformed, enabled=True)))
    transcript.append(attempt(lambda: registry.resolve("absent", "v0", "")))
    transcript.append(attempt(lambda: registry.resolve("z", "v0", "0" * 64)))
    transcript.append([(r.adapter_id, r.revision) for r in registry.snapshot()])
    record_property("observations", dumps(transcript, ensure_ascii=True, separators=(",", ":")))
    record_property("accepted_dict_serializations", str(registrations))
    assert registrations == [1, 1, 1]
