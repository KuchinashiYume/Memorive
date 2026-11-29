"""Malformed candidate IDs in a model response return the existing ranking diagnostic."""
from io import BytesIO
import json

import pytest
from memorive.models.gateway.local_multimodal_ranker import LocalMultimodalRankerAdapter
from tests.modules.model_gateway.test_local_multimodal_ranker import DIGEST, _batch, _binding


@pytest.mark.parametrize("candidate_ids, valid", [
    (["A", {"id": "B"}, "C"], False), (["A", ["B"], "C"], False),
    (["A", 4, "C"], False), (["A", "A", "C"], False),
    (["C", "A", "B"], True), (["A", "B"], False),
])
def test_invalid_candidate_sets_do_not_escape_the_adapter(candidate_ids, valid):
    binding = _binding()
    batch = _batch()
    calls = []
    def open_fixture(request, *, timeout):
        calls.append(request.get_method())
        if calls[-1] == "GET":
            reply = {"models": [{"model": binding["requested_model"], "digest": DIGEST}]}
        else:
            rankings = [{"query_id": batch["query_id"], "candidate_ids": candidate_ids}]
            reply = {"model": binding["requested_model"], "message": {"content": json.dumps({"rankings": rankings})}}
        return BytesIO(json.dumps(reply).encode("utf8"))
    outcome = LocalMultimodalRankerAdapter(urlopen=open_fixture).execute([batch], binding)
    assert calls == ["GET", "POST"]
    assert outcome.success is valid
    if valid:
        assert outcome.rankings == ({"query_id": batch["query_id"], "candidate_ids": candidate_ids},)
        assert outcome.error_code is None
    else:
        assert outcome.error_code == "RANKING_CANDIDATE_EXACT_SET_INVALID"
        assert outcome.rankings == () and outcome.receipt is None
