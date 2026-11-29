"""Replace a synthetic segment card after its receipt, before aggregation."""
from pathlib import Path

import pytest

from memorive.documents.workflow import segmented_distill as workflow
from test_segmented_distill_flow import CardDistiller, LONGER, distill, make_paper


@pytest.mark.parametrize("resume", [False, True])
def test_changed_segment_is_never_assembled_under_the_old_receipt(tmp_path, monkeypatch, resume):
    monkeypatch.setattr(workflow, "INPUT_MAX_CHARS", 3000)
    paper = make_paper(tmp_path / "paper", LONGER)
    fake = CardDistiller(stop_at_call=2 if resume else None)
    if resume:
        with pytest.raises(RuntimeError, match="the app was closed"):
            distill(tmp_path, paper, fake)
    previous_calls = len(fake.calls)
    original = workflow.CoreSegmentedDistiller._distill_segment
    replaced = []

    def replace_after_receipt(self, *args, **kwargs):
        path, receipt = original(self, *args, **kwargs)
        if not replaced:
            data = path.read_bytes()
            needle = b"key_results from "
            assert needle in data
            replacement = path.parent / "other.tmp"
            replacement.write_bytes(data.replace(needle, b"changed content from "))
            replacement.replace(path)
            replaced.append(path)
        return path, receipt

    monkeypatch.setattr(workflow.CoreSegmentedDistiller, "_distill_segment", replace_after_receipt)
    with pytest.raises(RuntimeError, match="SEGMENT_REPLAY_CONFLICT"):
        distill(tmp_path, paper, fake)
    assert len(replaced) == 1
    assert len(fake.calls) == previous_calls + (0 if resume else 1)
    assert not list(paper.glob("[[]Card[]]*.md"))
    assert not (tmp_path / "evidence" / "card_assembly.json").exists()
