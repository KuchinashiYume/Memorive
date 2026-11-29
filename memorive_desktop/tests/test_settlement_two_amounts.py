"""Match amounts only when at least two settlement sources actually supplied them."""
import json
from dataclasses import replace

import pytest

from memorive.models.gateway.accounting import DiscrepancyQueue, SettlementObservation, reconcile_observations


@pytest.mark.parametrize("pending", ["PROVISIONAL", "NOT_APPLICABLE", "NOT_ASSESSED"])
def test_one_observed_amount_cannot_match_an_axis_without_an_amount(tmp_path, pending):
    estimate = SettlementObservation("estimate", "attempt", "LOCAL_ESTIMATE", "OBSERVED", "synthetic", "synthetic",
                                     "alias-test", "TEST", "1.75", "evidence-1")
    upstream = replace(estimate, observation_id="upstream", axis="UPSTREAM_COST", status=pending, amount=None)
    result = reconcile_observations([upstream, estimate])
    assert result["observations"] == [estimate.as_dict(), upstream.as_dict()]
    assert result["reconciliation_status"] == "NOT_ASSESSED"
    assert result["reason_codes"] == (["SOURCE_NOT_ASSESSED"] if pending == "NOT_ASSESSED" else ["SETTLEMENT_SOURCE_PENDING"])
    queue = DiscrepancyQueue(tmp_path / "differences.jsonl")
    assert queue.append(result) == "appended" and queue.append(result) == "noop"
    assert queue.read() == [result]
    observed = replace(upstream, status="OBSERVED", amount="1.750")
    assert reconcile_observations([observed, estimate])["reconciliation_status"] == "MATCHED"
    assert reconcile_observations([replace(observed, amount="2"), estimate])["reconciliation_status"] == "MISMATCH_PENDING"
    assert queue.read() == [result]
