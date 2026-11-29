import json
from argparse import Namespace
from pathlib import Path

import pytest

from memorive.research.reports import cli


class DigestStarted(Exception):
    pass


@pytest.mark.parametrize("role", sorted(cli.INPUT_ANCHOR_ROLES) + [None])
def test_cli_freezes_the_bytes_supplied_to_digest_assembly(role, monkeypatch, tmp_path):
    root = tmp_path / cli.EXACT_SUCCESSOR_ROOT_NAME
    run_root = root / "20_A" / "A_ATTEMPT004"
    context_file = run_root / "run_contexts" / "context.json"
    context_file.parent.mkdir(parents=True)
    out = run_root / "result"
    paths = dict(cli.INPUT_ANCHOR_PATHS, source_manifest="00_manifest/source_snapshot_manifest.json")
    original = b'{"example":1}'
    entries = {}
    for name, relative in paths.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(original)
        entries[name] = {"path": relative, "bytes": len(original), "sha256": cli.sha256_bytes(original)}
    identity = dict(digest_kind="daily", window_start="2026-09-01", window_end="2026-09-02",
                    cutoff_at="2026-09-02", revision=1, supersedes_digest_id=None)
    context = dict(schema_version="1.0", candidate_id="candidate002", stage="A", successor_root=str(root),
                   run_root=str(run_root), source_manifest_sha256=cli.sha256_bytes(original),
                   candidate_generator_version=cli.GENERATOR_VERSION, exact_output_dir=str(out),
                   output_must_be_absent=True, input_anchors=entries, cli_identity=identity)
    context_file.write_text(json.dumps(context), encoding="utf-8")
    args = Namespace(**identity, run_context=str(context_file), output_dir=str(out),
                     source_manifest=str(root / paths["source_manifest"]))
    validated = cli._load_run_context
    def replace_after_validation(*args, **kwargs):
        result = validated(*args, **kwargs)
        if role is not None:
            (root / paths[role]).write_bytes(original + b"\n")
        return result
    monkeypatch.setattr(cli, "_load_run_context", replace_after_validation)

    # Each domain loader's public result includes the hash of the bytes it read.
    # Use a tiny schema document for each role so no formal acceptance pack is needed.
    read = cli.load_common_schema
    def source(path, *, manifest_schema_path, **kwargs):
        return {"manifest_sha256": read(path)[1], "manifest_schema_sha256": read(manifest_schema_path)[1],
                "events": []}
    def pair(path, **kwargs):
        return read(path)
    def triple(path, **kwargs):
        value, digest = read(path)
        return value, {}, digest
    monkeypatch.setattr(cli, "load_source_snapshot", source)
    for name in ("load_evidence_review_authority", "load_common_reference_authority"):
        monkeypatch.setattr(cli, name, pair)
    for name in ("load_actor_authority", "load_prior_digest_authority", "load_historical_authority"):
        monkeypatch.setattr(cli, name, triple)
    def assemble(*args, **kwargs):
        raise DigestStarted
    monkeypatch.setattr(cli, "build_digest", assemble)
    try:
        cli.run(args)
    except DigestStarted:
        if role is not None:
            pytest.fail("unbound input bytes reached digest assembly")
    except cli.ManifestIntegrityError as error:
        assert role is not None and role in str(error)
    assert not out.exists()
