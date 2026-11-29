"""An image replaced while the model list is queried must not be ranked as the earlier image."""
import base64
import hashlib
import json
from io import BytesIO

import pytest
from memorive.models.gateway.local_multimodal_ranker import LocalMultimodalRankerAdapter
from tests.modules.model_gateway.test_local_multimodal_ranker import DIGEST, _batch, _binding


@pytest.mark.parametrize("replace", [True, False])
def test_posted_images_match_the_frozen_candidate_bindings(tmp_path, replace):
    batch, binding = _batch(), _binding()
    initial, later = b"synthetic first rendering", b"synthetic different image"
    first = tmp_path / "first.png"
    second = tmp_path / "second.png"
    first.write_bytes(initial)
    second.write_bytes(b"other candidate")
    def digest(value):
        return hashlib.sha256(value).hexdigest().upper()
    for doc, path in zip(batch["documents"], [first, second]):
        doc["images"] = [{"path":str(path),"mime_type":"image/png","sha256":digest(path.read_bytes())}]
    calls = []
    def transport(request, *, timeout):
        calls.append(request)
        if request.get_method() == "GET":
            if replace:
                changed = tmp_path / "replacement.png"
                changed.write_bytes(later)
                changed.replace(first)
            result = {"models":[{"model":binding["requested_model"],"digest":DIGEST}]}
        else:
            result = {"model":binding["requested_model"],"message":{"content":json.dumps(
                {"rankings":[{"query_id":batch["query_id"],"candidate_ids":["A","C","B"]}]})}}
        return BytesIO(json.dumps(result).encode())
    outcome = LocalMultimodalRankerAdapter(urlopen=transport).execute([batch],binding,allowed_image_roots=[str(tmp_path)])
    if replace:
        assert (outcome.success,outcome.error_code,len(calls)) == (False,"IMAGE_HASH_MISMATCH",1)
        assert not outcome.rankings and outcome.receipt is None
    else:
        assert outcome.success and len(calls) == 2
        posted = json.loads(calls[1].data)["messages"][0]
        assert [base64.b64decode(value) for value in posted["images"]] == [initial,b"other candidate"]
        assert outcome.request_projection["image_sha256s"] == [digest(initial),digest(b"other candidate")]
        assert outcome.receipt["local_model_request_count"] == 1
