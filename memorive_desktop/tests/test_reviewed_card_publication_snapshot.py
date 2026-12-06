"""Admission publishes and checkpoints the bytes bound to the review receipt."""
from dataclasses import dataclass
import hashlib
import json
import os
from types import SimpleNamespace

import pytest

from memorive.documents.card_states.card_io import write_status
from memorive.documents.workflow import card_review
from memorive.documents.workflow.executor import CorePipelineExecutor
from tests.test_card_check_turned_off import CARD


@dataclass
class Reviewed:
    outcome: str = "active"


def setup(tmp_path):
    folder = tmp_path / "paper"
    stage = tmp_path / "stage"
    folder.mkdir()
    stage.mkdir()
    seed = stage / "[Card] paper.md"
    seed.write_text(CARD, encoding="utf8")
    (folder / "[Chunks] paper.jsonl").write_text('{"text":"Body text."}', encoding="utf8")
    target = folder / seed.name
    target.write_bytes(b"original previously admitted card")
    return folder, stage, seed, target


def replace_draft(draft):
    new = draft.with_suffix(".next")
    new.write_bytes(draft.read_bytes().replace(b"Body text.", b"Unreviewed replacement."))
    os.replace(new, draft)


@pytest.mark.parametrize("reuse", [False, True])
def test_draft_changes_while_waiting_for_admission(tmp_path, reuse):
    folder, stage, seed, target = setup(tmp_path)
    calls = []
    def reviewer(draft, **_kwargs):
        calls.append(draft)
        write_status(draft, "active")
        return Reviewed()
    if reuse:
        card_review.review_card_revision(seed, folder, stage, reviewer=reviewer)
    original = target.read_bytes()
    draft = stage / "04_card_revision" / seed.name
    approved = []
    def wait_then_modify():
        approved.append(draft.read_bytes())
        replace_draft(draft)
    with pytest.raises(ValueError, match="CARD_REVIEW_RECEIPT_BINDING_MISMATCH"):
        card_review.review_card_revision(seed, folder, stage, reviewer=reviewer, before_publish=wait_then_modify)
    assert target.read_bytes() == original
    draft.write_bytes(approved[0])
    assert card_review.review_card_revision(seed, folder, stage, reviewer=reviewer) == draft
    assert target.read_bytes() == approved[0] and len(calls) == 1


def test_draft_changes_after_bytes_selected_for_publication(tmp_path, monkeypatch):
    folder, stage, seed, target = setup(tmp_path)
    draft = stage / "04_card_revision" / seed.name
    original_publish = card_review._publish
    def publish(source, destination):
        if destination == target:
            replace_draft(draft)
        return original_publish(source, destination)
    monkeypatch.setattr(card_review, "_publish", publish)
    marked = []
    run = SimpleNamespace(completed=set(), stage_root=stage, folder=folder, card_path=seed,
                          context=SimpleNamespace(source_sha256="fixture", job_id="test-job"),
                          bridge=SimpleNamespace(node_enabled=lambda _: False),
                          start=lambda _: None, mark=marked.append)
    with pytest.raises(RuntimeError, match="Core_ADMITTED_CARD_CHECKPOINT_CONFLICT"):
        CorePipelineExecutor._review_and_admit_card(SimpleNamespace(task_control_store=None), run)
    receipt = json.loads((stage / "04_05_review_admission.json").read_text("utf8"))
    assert hashlib.sha256(target.read_bytes()).hexdigest().upper() == receipt["card_sha256"]
    assert not (stage / "05_admitted_card.md").exists()
    assert "05_CARD_ADMISSION" not in marked
