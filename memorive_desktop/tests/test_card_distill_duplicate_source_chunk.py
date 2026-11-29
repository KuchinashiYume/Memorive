"""Chunk identity must agree with the review and registry before a model sees the paper."""
import importlib
import json
from pathlib import Path

import pytest

distill = importlib.import_module("memorive.documents.card_distillation.distill")


@pytest.mark.parametrize("duplicate", [True, False])
def test_distill_chunk_identity_before_first_call(tmp_path, monkeypatch, duplicate):
    root = tmp_path
    (root / "[CleanMD] Paper.md").write_text(
        "---\npaper_id: Paper\ntitle: Offline example\ndata_ownership: self\n---\nSummary.\n",
        encoding="utf-8",
    )
    a, b = "First measured finding.", "Second independent result."
    second_id = "legacy-A" if duplicate else "legacy-B"
    rows = [{"chunk_id": cid, "text": text, "paper_id": "Paper", "data_ownership": "self"}
            for cid, text in (("legacy-A", a), (second_id, b))]
    (root / "[Chunks] Paper.jsonl").write_text(
        "\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8"
    )
    core = {field: {"value": [b] if field in distill.LIST_FIELDS else b,
                    "anchors": [{"chunk_id": second_id, "quote": b}]}
            for field in distill.CONTENT_FIELDS}
    replies = [core, {"key_data": []}, {}]
    calls = []
    def model(prompt, budget, **kwargs):
        calls.append(prompt)
        return {"text": json.dumps(replies[len(calls)-1]), "model": "synthetic"}
    monkeypatch.setattr(distill, "_call_distill", model)
    result = distill.distill(root)
    if duplicate:
        assert result.status == "failed" and result.error_type == "SourceInvalidError"
        assert "legacy-A" in result.error_message
        assert calls == [] and not any(p.name.startswith("[Card]") for p in root.iterdir())
    else:
        assert result.status == "completed" and len(calls) == 3
        assert a in calls[0] and b in calls[0]
        assert second_id in Path(result.card_path).read_text(encoding="utf-8")
