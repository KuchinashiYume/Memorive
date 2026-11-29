import json
from types import SimpleNamespace

import pytest

from memorive.models.validation.runner import LiveModelValidationRunner


@pytest.mark.parametrize("mode", ["duplicate", "mixed", "bool", "negative", "out_of_range", "string", "extra",
                                  "ordered", "shuffled", "legacy", "short", "wrong_model"])
def test_embedding_vectors_are_bound_to_input_positions(mode, tmp_path):
    calls = []
    model = "Qwen/Qwen3-VL-Embedding-8B"

    def request(**kwargs):
        body = json.loads(kwargs["body"])
        calls.append(body["input"])
        rows = [{"index": i, "embedding": [float(i + 1), 1.0]} for i in range(3)]
        if mode == "duplicate":
            rows[1]["index"] = 0
        elif mode == "mixed":
            del rows[2]["index"]
        elif mode == "bool":
            rows[1]["index"] = True
        elif mode == "negative":
            rows[1]["index"] = -1
        elif mode == "out_of_range":
            rows[2]["index"] = 3
        elif mode == "string":
            rows[1]["index"] = "1"
        elif mode == "extra":
            rows.append(None)
        elif mode == "legacy":
            for row in rows:
                del row["index"]
        elif mode == "shuffled":
            rows.reverse()
        elif mode == "short":
            rows.pop()
        return SimpleNamespace(status_code=200, body=json.dumps({
            "model": "other" if mode == "wrong_model" else model, "data": rows}).encode())

    runner = LiveModelValidationRunner(credential_resolver=lambda ref: b"fixture",
        preferences_loader=lambda: {"proxy_mode": "NONE", "proxy_address": "", "request_timeout_seconds": 30},
        scratch_root=tmp_path, http_transport=SimpleNamespace(request=request))
    service = {"provider": "SILICONFLOW_API_KEY", "credential_ref": "REF:fixture", "model_name": model}
    result = runner.execute_embeddings(profile_kind="API", service=service, model=service,
        inputs=["alpha", "beta", "gamma"], purpose="research_retrieval", timeout_seconds=30)
    assert calls == [["alpha", "beta", "gamma"]] and result["external_model_calls"] == 1
    if mode in {"ordered", "legacy", "shuffled"}:
        assert result["status"] == "PASS" and result["vectors"] == [[1.0,1.0],[2.0,1.0],[3.0,1.0]]
    else:
        reason = {"short":"EMBEDDING_VECTOR_COUNT_INVALID", "extra":"EMBEDDING_VECTOR_COUNT_INVALID",
                  "wrong_model":"EMBEDDING_RETURNED_MODEL_MISMATCH"}.get(mode, "EMBEDDING_VECTOR_INDEX_INVALID")
        assert (result["status"], result["reason"]) == ("FAILED", reason), "ambiguous vector positions"
        assert "vectors" not in result
