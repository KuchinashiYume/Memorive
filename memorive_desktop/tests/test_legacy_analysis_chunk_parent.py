"""Only actually resolved chunk evidence can be counted in the legacy chain."""
import json

import pytest

from memorive.documents.registry import ArtifactRegistry, register_adaptation
from memorive.documents.registry.adapters import P1LegacyAdapter, read_frontmatter
from tests.modules.artifact_registry.test_paper_chain_synthetic import CLOCK_AT, write_paper


@pytest.mark.parametrize("ids,card_chunk,relations", [
    ([], "c1", 3), (["missing"], "c1", 3), (["c1"], "missing", 3),
    ([], "missing", 2), (["c1", "c2"], "c1", 4),
])
def test_registered_parents_and_mapping_summary(tmp_path, ids, card_chunk, relations):
    paper = tmp_path / "paper"
    write_paper(paper, card_chunk=card_chunk)
    path = next(paper.glob("[[]Analysis[]]*.md"))
    fm = read_frontmatter(path)
    fm["context_pack"]["chunk_ids"] = ids
    path.write_text("---\n" + json.dumps(fm, default=str) + "\n---\nRaw analysis.\n", encoding="utf-8")
    old_bytes = {p.name: p.read_bytes() for p in paper.iterdir()}
    adapter = P1LegacyAdapter(authority_run_ref="synthetic", registered_at=CLOCK_AT,
                              release_manifest_ref="synthetic:manifest")
    result = adapter.adapt_bonakdarpour(paper)
    reg = ArtifactRegistry(tmp_path / "registry")
    assert register_adaptation(reg, result) == ["appended"] * 6
    analysis = reg.get(result.by_type("analysis_markdown")["artifact_id"])
    source_ids = analysis["source_scope"]["source_artifact_ids"]
    assert bool(source_ids) == bool(ids and "missing" not in ids)
    assert any(r["requirement"] == "source_chunks" for r in analysis["unresolved_parent_requirements"]) == (not source_ids)
    count = sum(len(env["parent_artifacts"]) for env in reg.artifacts())
    assert count == relations == result.mapping_summary["resolved_relations"]
    assert {p.name: p.read_bytes() for p in paper.iterdir()} == old_bytes
