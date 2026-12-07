import json

import pytest

from memorive.documents.card_review import repair_flow
from tests.modules.evidence_review.test_repair_flow import _batch_response


@pytest.mark.parametrize("damage", ["root_list", "wrong_location", "out_of_range", "missing_rule", "intact", "truncated"])
def test_initial_review_recovers_its_own_checkpoint(tmp_path, damage):
    location = "by_field.method"
    card = tmp_path / "card.md"
    # The review reads the paper's chunks beside the card, for the scope of each part.
    (tmp_path / "[Chunks] card.jsonl").write_text(json.dumps({"chunk_id": "src", "text": "Other method"}) + "\n",
                                                encoding="utf-8")
    content = {"method": ["First method"], "source_anchor": {"by_field": {"method": [{"chunk_id": "src"}]}}}
    row = dict(location=location, item_index=0, rule="R1", card_quote="First", source_quote="Other",
               evidence_relation="direct_conflict")
    calls = []
    def model(prompt):
        calls.append(prompt)
        return _batch_response({location: [0]}, [row])
    def review():
        return repair_flow._initial_review(card, content, {"src": "Other method"}, call_verify=model,
                                           bypass_cache=False, counts={"verify": 0, "initial_verify": 0})
    original = review()
    path, = (tmp_path / ".evidence_review_node04_batches").glob("*.json")
    saved = json.loads(path.read_text("utf-8"))
    if damage == "root_list":
        saved = []
    elif damage == "wrong_location":
        saved["rows"][0]["location"] = "by_field.other"
    elif damage == "missing_rule":
        del saved["rows"][0]["rule"]
    elif damage == "out_of_range":
        saved["rows"][0]["item_index"] = 4
    path.write_text("{" if damage == "truncated" else json.dumps(saved), encoding="utf-8")
    try:
        repeated = review()
    except (AttributeError, KeyError, IndexError) as exc:
        pytest.fail("checkpoint recovery: " + type(exc).__name__)
    assert repeated == original
    assert len(calls) == (1 if damage == "intact" else 2)
