"""Bind both preview steps to the reviewed item's stable identity and revision."""
from copy import deepcopy

import pytest

from memorive.sessions.refinement import ConversationContractError
from memorive.sessions.refinement.decision import make_refinement_decision_receipt
from memorive.sessions.refinement.destination import make_destination_projection
from memorive.sessions.refinement.knowledge_feedback_adapter import make_knowledge_feedback_candidate_preview
from tests.modules.decision_log.test_refinement_decision import first_item


def reviewed():
    item = first_item()
    item["refinement_type"] = "REUSABLE_METHOD"
    decision = make_refinement_decision_receipt(decision_id="approval", item=item, decision="ACCEPT",
        decided_by="owner", decided_at="2026-01-01T00:00:00Z", reason="reviewed")
    return item, decision


@pytest.mark.parametrize("key,new", [("item_id", "previous"), ("item_revision", 3)])
def test_edited_receipt_cannot_point_a_different_approval_at_an_item(key, new):
    item, decision = reviewed()
    decision[key] = new
    with pytest.raises(ConversationContractError, match="BINDING_MISMATCH"):
        make_destination_projection(projection_id="projection", item=item, decision_receipt=decision)


def test_knowledge_preview_checks_the_projection_ref_as_well_as_its_saved_hash():
    item, decision = reviewed()
    projection = make_destination_projection(projection_id="projection", item=item, decision_receipt=decision)
    edited = deepcopy(item)
    edited["item_id"] = "other"
    with pytest.raises(ConversationContractError, match="BINDING_MISMATCH"):
        make_knowledge_feedback_candidate_preview(preview_id="knowledge", item=edited, projection=projection)
    # Corrections to an item's words remain readable under its actual identity.
    item["candidate_text"] = "A corrected sentence"
    restored = make_knowledge_feedback_candidate_preview(preview_id="knowledge", item=item, projection=projection)
    assert restored["candidate_text"] == item["candidate_text"]
    assert restored["formal_ingest_authorized"] is False and restored["side_effect_total"] == 0
