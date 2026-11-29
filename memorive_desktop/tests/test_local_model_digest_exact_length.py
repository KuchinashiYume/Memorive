import json

import pytest

from memorive.models.local.product_controller import LocalModelProductController as Controller


@pytest.mark.parametrize("source", ["discovery", "persisted"])
@pytest.mark.parametrize("digest,valid", [
    ("a" * 64, True), ("Aa" * 32, True), (None, False), ("a" * 63, False),
    ("a" * 65, False), ("a" * 64 + "-other", False), (" " + "a" * 64, False), ("a" * 64 + " ", False)])
def test_only_a_digest_the_transport_can_match_qualifies_for_execution(tmp_path, monkeypatch, source, digest, valid):
    c = Controller(tmp_path)
    monkeypatch.setattr(c, "_installed_tools", lambda: [])
    state = c._load()
    row = next(row for row in state["endpoints"].values() if row["kind"] == "ollama")
    details = (Controller._model_details_from_payload("ollama", {"models": [{"model": "sample", "digest": digest}]})
               if source == "discovery" else [{"model_name": "sample", "model_digest": digest}])
    row["last_verification"] = {"service_reachable": True, "models": ["sample"], "model_details": details}
    c.state_path.write_text(json.dumps(state), encoding="utf8")
    result = c.call("local_models.list", {})["recognized_models"][0]
    assert (result["execution_eligible"], result["exact_identity_available"], result["model_digest"]) == (
        valid, valid, digest.upper() if valid else None), "digest consumed by transport"
    assert c.call("local_models.effect_metrics", {})["loopback_http_requests"] == 0
