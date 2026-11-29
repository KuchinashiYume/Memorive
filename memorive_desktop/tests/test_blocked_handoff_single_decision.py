"""A blocked attempt carries one selection and one block decision into the channel ledger."""
from copy import deepcopy

import pytest

from memorive.models.channels.evidence import ChannelAttemptBuilder
from memorive.models.gateway.execution_core import HandoffContract, HandoffViolation
from tests.modules.run_ledger.test_channel_evidence import CORE_SCHEMA, FIXED_CLOCK, binding, blocked_handoff


@pytest.mark.parametrize("duplicate", ["selection", "route_block", None])
def test_each_blocked_ledger_reference_has_one_authoritative_event(duplicate):
    initial = blocked_handoff()
    objects = []
    for event in initial["events"][:-1]:
        kind, payload = event["event_type"], event["payload"]
        objects.append((kind, payload))
        if duplicate == kind:
            other = deepcopy(payload)
            other["object_id"] += "_second"
            objects.append((kind, other))
    contract = HandoffContract(CORE_SCHEMA, clock=FIXED_CLOCK)
    def rebuild():
        return contract.build(job_id=initial["job_id"], attempt_id=initial["attempt_id"],
                              objects=objects, terminal=initial["events"][-1]["payload"])
    if duplicate:
        with pytest.raises(HandoffViolation, match="HANDOFF_EXECUTION_EVENT_SET_INVALID"):
            handoff = rebuild()
            record = ChannelAttemptBuilder(CORE_SCHEMA, clock=FIXED_CLOCK).build(
                handoff, binding("BLOCKED_BEFORE_START", initial))
            pytest.fail(f"Accepted {len(handoff['events'])} events but projected only "
                        f"{record['channel_evidence'][duplicate + '_ref']}")
    else:
        handoff = rebuild()
        record = ChannelAttemptBuilder(CORE_SCHEMA, clock=FIXED_CLOCK).build(handoff, binding("BLOCKED_BEFORE_START", initial))
        assert handoff == initial and record["handoff_identity"]["event_count"] == 3
        assert record["channel_evidence"]["selection_ref"] == handoff["events"][0]["object_ref"]
        assert record["channel_evidence"]["route_block_ref"] == handoff["events"][1]["object_ref"]
