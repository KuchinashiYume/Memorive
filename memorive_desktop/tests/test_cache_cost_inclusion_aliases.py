"""Cache evidence has the same inclusion requirements regardless of the provider's field name."""
from pathlib import Path
from types import SimpleNamespace

import pytest

from memorive.models.gateway import cost


@pytest.mark.parametrize("cache", [
    {"prompt_cache_hit_tokens": 4}, {"input_tokens_details": {"cached_tokens": 4}},
    {"cached_input_tokens": 4}, {"cachedContentTokenCount": 4}, {"cache_read_tokens": 4},
    {"cache_creation_input_tokens": 4}, {"prompt_tokens_details": {"cached_tokens": 4}},
])
def test_positive_cache_counts_require_reported_inclusion_semantics(monkeypatch, cache):
    slot = SimpleNamespace(model_id="deepseek-v4-flash", api_key_env=None)
    catalog = Path(cost.__file__).parent / "accounting/pricing/price_catalog_v1.json"
    manager = cost.CostManager(SimpleNamespace(price_catalog_path=catalog, pricing_status=lambda: "LOCAL"))
    writes = []
    monkeypatch.setattr(cost, "log_accounting", lambda *args, **kwargs: writes.append(kwargs))
    result = dict(model=slot.model_id, accounting_observed_at="2026-08-01T00:00:00Z",
                  model_alias_binding_ref="synthetic", accounting_region="GLOBAL",
                  usage=dict(input_tokens=10, output_tokens=0, **cache))
    def record():
        assert manager.record("analyze", result, slot, "synthetic", cache_hit=False) is result
        return writes[-1]["context"]["accounting_envelope"]
    unknown = record()
    assert unknown["unavailable_reasons"] == ["INPUT_CACHE_INCLUSION_SEMANTICS_MISSING"]
    assert unknown["local_estimate"] is None and writes[-1]["est_cost"] is None
    for included in (True, False):
        result["input_includes_cache"] = included
        known = record()
        if "cache_creation_input_tokens" in cache:
            assert known["unavailable_reasons"] == ["RATE_MISSING_CACHE_WRITE"]
        else:
            assert known["accounting_status"] == "EXACT_FROM_REPORTED_USAGE"
            assert known["breakdown"][0]["tokens"] == (6 if included else 10)
            assert known["breakdown"][1]["tokens"] == 4
    assert len(writes) == 3
