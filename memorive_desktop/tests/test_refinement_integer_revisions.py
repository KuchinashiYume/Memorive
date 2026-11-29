import pytest
from memorive.sessions.refinement import decision
from tests.modules.decision_log.test_refinement_decision import first_item,NOW

@pytest.mark.parametrize("field",["revision","item_revision"])
@pytest.mark.parametrize("bad",[None,"1",1.5,True,0])
def test_validly_hashed_non_integer_revisions_use_the_decision_error(field,bad):
    original=decision.make_refinement_decision_receipt(decision_id="decision-001",item=first_item(),
        decision="ACCEPT",decided_by="SYNTHETIC_HUMAN_FIXTURE",decided_at=NOW,reason="synthetic")
    assert decision.validate_refinement_decision_receipt(original)==original
    payload={key:value for key,value in original.items() if key!="content_hash"}
    malformed=decision.make_hashed_payload({**payload,field:bad})
    with pytest.raises(decision.ConversationContractError,match=f"^REFINEMENT_DECISION_{field.upper()}_INVALID$"):
        decision.validate_refinement_decision_receipt(malformed)
