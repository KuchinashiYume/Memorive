"""A malformed optional collection must not discard the completed core card."""
import importlib
import json
from pathlib import Path

import pytest
import yaml

distill = importlib.import_module("memorive.documents.card_distillation.distill")


@pytest.mark.parametrize("block,bad", [
    ("comparison_context", 2), ("terms", True), ("citations", 1.25),
    ("limitations", 7), ("outlook", True), ("terms", None),
])
def test_distill_publishes_other_auxiliary_blocks(tmp_path, monkeypatch, block, bad):
    prose = "The source describes an ordinary observation."
    paper = {"title": "Synthetic observation", "paper_id": "Paper", "data_ownership": "self"}
    (tmp_path / "[CleanMD] Paper.md").write_text(
        "---\n" + yaml.safe_dump(paper) + "---\n" + prose, encoding="utf-8"
    )
    chunk = {**paper, "chunk_id": "Paper#c1", "text": prose}
    (tmp_path / "[Chunks] Paper.jsonl").write_text(json.dumps(chunk), encoding="utf-8")
    core = {field: {"value": [prose] if field in distill.LIST_FIELDS else prose,
                    "anchors": [{"chunk_id": chunk["chunk_id"], "quote": prose}]}
            for field in distill.CONTENT_FIELDS}
    aux = {"terms": [{"term": "signal", "definition": "the observed measurement"}],
           "citations": [{"ref": "Appendix", "relation": "source method"}],
           "author_limitations_outlook": {}}
    container = aux["author_limitations_outlook"] if block in {"limitations", "outlook"} else aux
    container[block] = bad
    replies = [core, {"key_data": []}, aux]
    calls = []
    def model(prompt, budget, **kwargs):
        calls.append(kwargs.get("response_contract"))
        return {"text": json.dumps(replies[len(calls) - 1]), "model": "synthetic"}
    monkeypatch.setattr(distill, "_call_distill", model)
    answer = distill.distill(tmp_path)
    assert answer.status == "completed", answer
    assert calls == [None, None, "distill_aux_v1"]
    body = Path(answer.card_path).read_text(encoding="utf-8")
    assert prose in body
    assert ("source method" if block == "terms" else "the observed measurement") in body
