from datetime import datetime, timezone

import pytest

from memorive.desktop.settings.reference_pricing import POLICY, enrich_records, quote_binding, regular_price


PRICE = {"prompt": 1, "completion": 2}


@pytest.mark.parametrize("identifier,returned,expected", [
    ("local/model", None, False), ("openrouter/free", None, False),
    ("local/model", [], False), ("local/model", {}, False),
    ("local/model", "other/model", False), ("local/model", "local/model", True),
    ("local/model-preview", "local/model", True), ("local/model", "local/canonical", True),
])
def test_verified_quote_requires_a_named_model(identifier, returned, expected):
    pricing = {"prompt": 0, "completion": 0} if identifier == "openrouter/free" else PRICE
    payload = {"data": {"endpoints": [{"pricing": pricing}]}}
    if returned is not None:
        payload["data"]["id"] = returned
    result = regular_price(identifier, pricing, payload, canonical_model_id="local/canonical")
    assert result["status"] == ("VERIFIED" if expected else "UNVERIFIED")
    if not expected:
        assert result["reason"] == "REFERENCE_PRICE_MODEL_MISMATCH"


@pytest.mark.parametrize("model_id,old_fields,expect_fetch", [
    ("local/model", {"resolved_model_id": None, "alias_evidence": "EXACT_PREVIEW_SUFFIX_SUCCESSOR_FROM_REQUESTED_ENDPOINT"}, True),
    ("openrouter/free", {"selection": "EXPLICIT_ZERO_PRICE_ROUTER_CATALOG", "returned_model_id": None}, True),
    ("local/model-preview", {"resolved_model_id": "local/model", "alias_evidence": "EXACT_PREVIEW_SUFFIX_SUCCESSOR_FROM_REQUESTED_ENDPOINT"}, False),
    ("local/model", {}, False),
])
def test_invalid_saved_identity_is_refreshed(model_id, old_fields, expect_fetch):
    pricing = {"prompt": 0, "completion": 0} if model_id == "openrouter/free" else PRICE
    prior = {"status": "VERIFIED", "policy": POLICY, "model_id": model_id,
             "retrieved_at": datetime.now(timezone.utc).isoformat(),
             "catalog_quote_sha256": quote_binding(pricing), **old_fields}
    calls = []

    def fetch(identifier, _url):
        calls.append(identifier)
        return {"data": {"id": model_id, "endpoints": [{"pricing": pricing}]}}, {}

    rows = [{"model_id": model_id, "operational": {"pricing": pricing}}]
    old = [{"model_id": model_id, "operational": {"regular_pricing": prior}}]
    result = enrich_records(rows, fetch, prior_records=old)
    assert calls == ([model_id] if expect_fetch else [])
    assert result[0]["operational"]["regular_pricing"]["status"] == "VERIFIED"
