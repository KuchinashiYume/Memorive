import json

import pytest

from memorive.documents.card_review import transcription as tx
from tests.modules.evidence_review.test_repair_flow import _batch_response


@pytest.mark.parametrize("field,value,valid", [
    ("item_index", False, False), ("item_index", 0.0, False), ("item_index", [], False),
    ("location", {}, False), ("status", [], False), ("item_index", 0, True),
    ("status", "supported", True),
])
def test_judgment_metadata_binds_a_real_item_or_retries(field, value, valid):
    location = "by_field.method"
    items = {location: [0]}
    correct = _batch_response(items)
    result = json.loads(correct)
    result["item_reviews"][0][field] = value
    calls = []
    def first(prompt):
        calls.append("first")
        return json.dumps(result)
    def retry(prompt):
        calls.append("retry")
        return correct
    subject = tx._Subject(location, "method", "An example.", ["chunk"])
    try:
        rows, problems = tx._run_batch_stage_with_one_contract_retry(
            "Review.", stage="initial", expected_locations=[location], expected_items=items,
            subjects_by_location={location: subject}, chunk_texts={"chunk": "An example."},
            call=first, retry_call=retry,
        )
    except TypeError as exc:
        pytest.fail("judgment index contract: " + str(exc))
    assert calls == (["first"] if valid else ["first", "retry"]), "judgment index contract"
    assert rows == problems == []
