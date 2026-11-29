import json

import pytest

from memorive.research.ranking.research_fields import ensure_fields
from memorive.research.workspace.service import ResearchWorkspace
from test_evidence_index import add_paper
from tests.modules.retrieval_weighting.test_formal_runtime import _load


@pytest.mark.parametrize("field,location,accepted", [
    ("research_question", "by_field.research_question", True), ("method", "by_field.method", True),
    ("method", "method", True), ("method", "by_field.boundary_conditions", False),
])
def test_reviewed_card_keeps_surviving_fields_in_research_index(tmp_path, field, location, accepted):
    card = _load("source_snapshot_public_safe.json")["records"][0]["card"]
    value = card[field]
    card.update(completion_status="passed_with_omissions", omissions=[{
        "paper_id": card["source_anchor"]["paper_id"], "location": location, "item_index": 0,
        "removed_value": value[0] if isinstance(value, list) else value,
        "disposition": "unverified", "status": "removed_from_final_card", "related_anchors": [],
        "initial_report_id": "initial", "final_report_id": "final",
        "attempts": {"initial_review_calls": 1, "repair_calls": 1, "targeted_review_calls": 0}}])
    card[field] = None
    service = ResearchWorkspace(tmp_path / "workspace", catalog=lambda: [])
    try:
        material = add_paper(service, tmp_path / "library", name="synthetic.card.json",
                             text=json.dumps(card, ensure_ascii=False))
        artifact = service.store.get("artifact", material["id"])
        result = ensure_fields(service.index, {material["id"]: artifact})
        assert result["rejected"] == ([] if accepted else [material["id"]])
        if accepted:
            stored = service.store.get("research_field_index", material["id"])
            paths = [service.store.get("research_field", fid)["field_path"] for fid in stored["field_ids"]]
            assert "key_results" in paths and not any(p.split("/")[0] == field for p in paths)
    finally:
        service.close()
