"""An exact money projection requires observed input and output counts, including explicit zeros."""
from pathlib import Path
from types import SimpleNamespace

import pytest

from memorive.models.gateway import cost
from memorive.models.gateway.accounting import AccountingContractError, UsageObservation


@pytest.mark.parametrize("usage,expected", [
    ({"total_tokens": 20}, None),
    ({"input_tokens": 20}, None),
    ({"completion_tokens": 20}, None),
    ({"prompt_tokens": 0, "completion_tokens": 0}, "0"),
    ({"input_tokens": 10, "output_tokens": 5}, "0.00002"),
    ({}, None),
])
def test_cost_log_preserves_unknown_components_and_explicit_zero(monkeypatch, usage, expected):
    path = Path(cost.__file__).parent / "accounting" / "pricing" / "price_catalog_v1.json"
    manager = cost.CostManager(SimpleNamespace(price_catalog_path=path, pricing_status=lambda: "LOCAL"))
    slot = SimpleNamespace(model_id="deepseek-v4-flash", api_key_env=None)
    result = {"model": slot.model_id, "usage": usage, "model_alias_binding_ref": "synthetic-binding",
              "accounting_observed_at": "2026-07-04T00:00:00Z", "accounting_region": "GLOBAL"}
    writes = []
    monkeypatch.setattr(cost, "log_accounting", lambda *args, **kwargs: writes.append(kwargs))
    assert manager.record("analyze", result, slot, "synthetic", cache_hit=False) is result
    assert len(writes) == 1
    envelope = writes[0]["context"]["accounting_envelope"]
    assert envelope["local_estimate"] == expected
    if expected is None:
        assert envelope["accounting_status"] == "NOT_ASSESSED" and writes[0]["est_cost"] is None
        assert "USAGE_EVIDENCE_MISSING" in envelope["unavailable_reasons"]
    else:
        assert envelope["accounting_status"] == "EXACT_FROM_REPORTED_USAGE"
        assert writes[0]["est_cost"] == {"currency": "CNY", "value": float(expected)}


def test_explicitly_invalid_complete_usage_keeps_its_contract_error():
    with pytest.raises(AccountingContractError, match="input_tokens must be a non-negative integer"):
        UsageObservation.from_provider_usage({"prompt_tokens": -1, "completion_tokens": 0})
