"""A card write that fails and then cannot remove its temporary file leaves that file, and now a log line.

The four writers of a card or a review record (card_states/card_io.write_status,
card_distillation/card.apply_field_credibility and finalize_card_after_repair, card_review/repair_flow
._atomic_write) write a temporary file beside the target and move it over the target. When the move fails
they remove the temporary file and raise the move's error. When that removal fails too (on Windows: another
program, such as a sync tool or a virus scanner, still has the file open) the temporary file stays beside
the card. That used to leave no trace; it is now one runtime-log entry naming the step and the kind of
error, and a log that cannot be written changes nothing. The cards are real cards made by the card
writer; only the two refusals of the operating system are imitated.
"""
from __future__ import annotations

import json
import os

import pytest

import memorive.platform.logs as logs
from memorive.documents.card_distillation import card as card_module
from memorive.documents.card_distillation.card import CONTENT_FIELDS, build_card, write_card
from memorive.documents.card_distillation.config import CARD_SCHEMA_VERSION
from memorive.documents.card_review import repair_flow
from memorive.documents.card_states import card_io


class Held:
    """The os module as these writers see it while another program holds the files open."""

    def __init__(self, *, unlink_refused):
        self.unlink_refused = unlink_refused

    def __getattr__(self, name):
        return getattr(os, name)

    def replace(self, *args, **kwargs):
        raise PermissionError(13, "held by another program")

    def unlink(self, *args, **kwargs):
        if self.unlink_refused:
            raise PermissionError(13, "held by another program")
        return os.unlink(*args, **kwargs)


def make_card(folder):
    fields = {
        "research_question": "Which treatment works?",
        "research_object": ["dye wastewater"],
        "method": ["Five reactors"],
        "key_results": "Removal was 77.20 ± 2.97%.",
        "author_conclusion": "The treatment was effective.",
        "boundary_conditions": ["Mesophilic operation"],
    }
    by_field = {field: [{"chunk_id": "Paper#c1", "quote": None, "section_page": "p1"}] for field in CONTENT_FIELDS}
    fm = build_card(paper_id="Paper", title="Secret title", data_ownership="self", fields=fields,
                    by_field=by_field, distill_model="deepseek-v4-pro", distilled_at="2026-07-13T12:00+08:00",
                    schema_version=CARD_SCHEMA_VERSION, key_data=[])
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "[Card][Paper] Secret title.md"
    write_card(path, fm)
    return path, fm, fields, by_field


def writers(path, fm, fields, by_field):
    return {
        "write_status": (card_io, lambda: card_io.write_status(path, "active")),
        "apply_field_credibility": (card_module, lambda: card_module.apply_field_credibility(
            path, fm["field_credibility"], [])),
        "finalize_card_after_repair": (card_module, lambda: card_module.finalize_card_after_repair(
            path, fields=fields, by_field=by_field, key_data=[], field_credibility=fm["field_credibility"],
            omissions=[], completion_status="complete")),
        "repair_atomic_write": (repair_flow, lambda: repair_flow._atomic_write(path, b"secret record")),
    }


def entries(folder):
    path = folder / "log.txt"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def run(tmp_path, monkeypatch, step, *, unlink_refused):
    folder = tmp_path / step / ("refused" if unlink_refused else "removed")
    path, fm, fields, by_field = make_card(folder)
    module, write = writers(path, fm, fields, by_field)[step]
    before = path.read_bytes()
    monkeypatch.setattr(module, "os", Held(unlink_refused=unlink_refused))
    try:
        with pytest.raises(PermissionError):
            write()
    finally:
        monkeypatch.setattr(module, "os", os)
    assert path.read_bytes() == before
    return sorted(item.name for item in folder.iterdir() if item != path)


@pytest.mark.parametrize("step", ["write_status", "apply_field_credibility", "finalize_card_after_repair",
                                  "repair_atomic_write"])
def test_a_temporary_file_a_failed_write_cannot_remove_is_logged(tmp_path, monkeypatch, step):
    log_dir = tmp_path / "log"
    monkeypatch.setenv("MEMORIVE_RUNTIME_LOG_LOG_DIR", str(log_dir))

    assert run(tmp_path, monkeypatch, step, unlink_refused=False) == []
    assert not [e for e in entries(log_dir) if (e.get("context") or {}).get("step") == step]

    left = run(tmp_path, monkeypatch, step, unlink_refused=True)
    assert len(left) == 1 and left[0].startswith(".")  # the temporary file stays beside the card
    failed = [e for e in entries(log_dir) if (e.get("context") or {}).get("step") == step]
    assert len(failed) == 1 and failed[0]["context"] == {"step": step, "error": "PermissionError"}
    text = json.dumps(failed[0], ensure_ascii=False)
    assert "Secret" not in text and "secret" not in text and left[0] not in text and "held" not in text


@pytest.mark.parametrize("step", ["write_status", "apply_field_credibility", "finalize_card_after_repair",
                                  "repair_atomic_write"])
def test_a_log_that_cannot_be_written_changes_nothing(tmp_path, monkeypatch, step):
    def broken(*args, **kwargs):
        raise OSError("log unavailable")

    monkeypatch.setattr(logs, "log_error", broken)
    assert len(run(tmp_path, monkeypatch, step, unlink_refused=True)) == 1
