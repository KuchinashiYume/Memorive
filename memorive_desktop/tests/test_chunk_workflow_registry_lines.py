"""Normal workflow and legacy registration read exactly the chunk rows emitted by the writer."""
import json
from types import SimpleNamespace

import pytest

from memorive.documents.registry.adapters import AdapterError, P1LegacyAdapter
from memorive.documents.workflow.executor import CorePipelineExecutor
from tests.modules.artifact_registry.test_paper_chain_synthetic import CLOCK_AT, PAPER, write_paper


@pytest.mark.parametrize("ending", [b"\n", b"\r\n", b"\r"])
@pytest.mark.parametrize("entry", ["workflow", "registry"])
def test_literal_text_separators_survive_workflow_and_registry(tmp_path, entry, ending):
    folder = tmp_path / "paper"
    write_paper(folder)
    chunks = next(folder.glob("*.jsonl"))
    rows = [json.loads(line) for line in chunks.read_text("utf8").splitlines()]
    rows[0]["text"] += " Reported\u0085in\u2028another\u2029section."
    raw = ending.join(json.dumps(row, ensure_ascii=False).encode() for row in rows) + ending
    chunks.write_bytes(raw)
    if entry == "workflow":
        executor = SimpleNamespace(_one=CorePipelineExecutor._one)
        assert CorePipelineExecutor._load_chunks(executor, folder, PAPER) == (rows, {r["chunk_id"]: r["text"] for r in rows})
    else:
        adapter = P1LegacyAdapter(authority_run_ref="synthetic", registered_at=CLOCK_AT, release_manifest_ref="synthetic://release")
        adapted = adapter.adapt_bonakdarpour(folder)
        chunks_id = adapted.by_type("chunks_jsonl")["artifact_id"]
        assert adapted.by_type("card_markdown")["parent_artifacts"][0]["parent_artifact_id"] == chunks_id
        assert adapted.by_type("analysis_markdown")["parent_artifacts"][0]["parent_artifact_id"] == chunks_id
        chunks.write_bytes(raw + ending)
        with pytest.raises(AdapterError, match="invalid Chunks JSONL at line 3"):
            adapter.adapt_bonakdarpour(folder)
        return
    assert chunks.read_bytes() == raw
