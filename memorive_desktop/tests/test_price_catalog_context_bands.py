"""One dated price profile can carry adjacent context bands for the same model."""
import json

import pytest

from memorive.models.gateway.accounting import AccountingContractError, AccountingKernel, PriceQuery, UsageObservation


def tariff(low, high, rate):
    return dict(profile_id="p", revision="r", returned_model="synthetic", currency="TEST", region="GLOBAL",
                service_tier="standard", effective_from="2025-01-01T00:00:00Z", effective_until=None,
                context_min_tokens=low, context_max_tokens=high, source_ref="synthetic-table",
                rates_per_million=dict(input=rate, output="0", cache_read=None, cache_write=None))


def load(tmp_path, rows):
    file = tmp_path / "prices.json"
    file.write_text(json.dumps(dict(schema_version="PriceCatalog-v1", snapshot_id="snapshot",
                                   revision="r", source="synthetic", profiles=rows)), "utf8")
    return AccountingKernel.from_catalog_path(file)


@pytest.mark.parametrize("reverse", [False, True])
def test_adjacent_context_bands_pick_one_rate_in_either_catalog_order(tmp_path, reverse):
    rows = [tariff(0, 1000, "1"), tariff(1000, None, "2")]
    kernel = load(tmp_path, rows[::-1] if reverse else rows)
    for context, cost in [(0, "1"), (999, "1"), (1000, "2"), (1001, "2")]:
        query = PriceQuery("p", "r", "synthetic", "synthetic", "binding", "2025-01-01T00:00:00Z",
                           "GLOBAL", "TEST", context_tokens=context)
        usage = UsageObservation(1000000, 0)
        quote, observed = kernel.quote(query, usage), kernel.observe(query, usage)
        assert quote.local_estimate == observed.local_estimate == cost
        assert quote.accounting_status == "CONSERVATIVE_QUOTE" and observed.accounting_status == "EXACT_FROM_REPORTED_USAGE"
        assert observed.breakdown[0]["rate_per_million"] == cost and len(observed.breakdown) == 4


@pytest.mark.parametrize("bands", [[(0, 1000), (0, 1000)], [(0, 1000), (999, None)], [(1000, None), (0, None)]])
def test_duplicate_or_overlapping_bands_still_fail_before_any_quote(tmp_path, bands):
    with pytest.raises(AccountingContractError, match="ambiguous duplicate tariff key"):
        load(tmp_path, [tariff(a, b, str(i + 1)) for i, (a, b) in enumerate(bands)])
