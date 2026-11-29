"""Invalid model action values follow the existing local recovery contract."""
import json

import pytest

from memorive.documents.card_distillation.anchor_repair import canonical_sha256, recover_core_anchors_once
from memorive.documents.card_distillation.card import CONTENT_FIELDS


@pytest.mark.parametrize("action", [[], {}, "unexpected", None])
@pytest.mark.parametrize("keep", [True, False])
def test_invalid_action_uses_local_removal(action, keep):
    known = {"chunk_id": "c1", "quote": None}
    absent = {"chunk_id": "missing", "quote": None}
    core = {field: {"value": "source content", "anchors": [known]} for field in CONTENT_FIELDS}
    target = CONTENT_FIELDS[0]
    core[target]["anchors"] = [known, absent] if keep else [absent]
    digest = canonical_sha256(core)
    def reply(prompt):
        return {"text": json.dumps({"paper_id": "paper", "authoritative_sha256": digest, "repairs": [{
            "field": target, "anchor_index": int(keep), "bad_chunk_id": "missing",
            "action": action, "replacement_anchors": [], "reason": "unsupported action",
        }]})}
    outcome = recover_core_anchors_once(
        core, paper_id="paper", chunk_texts={"c1": "source content"},
        prompt_body="Review\n__ANCHOR_REPAIR_BUNDLE_JSON__", prompt_version="v1", call_repair=reply,
    )
    assert outcome.status == ("fallback_dropped_invalid_anchors" if keep else "unrecoverable")
    assert outcome.attempts == 1 and outcome.repairs == []
    assert outcome.obj[target]["anchors"] == ([known] if keep else [])
    assert "action is invalid" in outcome.error
    assert outcome.dropped_anchor_entries[0]["bad_chunk_id"] == "missing"
    assert canonical_sha256(core) == digest
