"""Existing discrepancy evidence stays readable and byte-stable across unresolved retries."""
import json

import pytest

from memorive.models.gateway.accounting import AccountingContractError, DiscrepancyQueue, SettlementObservation, reconcile_observations


@pytest.mark.parametrize("sep", ["\u0085", "\u2028", "\u2029", "\n"])
def test_discrepancy_queue_uses_physical_rows_for_copied_evidence_refs(tmp_path, sep):
    source = "review note" + sep + "second part"
    observed = SettlementObservation("ob", "attempt", "LOCAL_ESTIMATE", "OBSERVED", "synthetic", "synthetic",
                                     "binding", "TEST", "1", source)
    result = reconcile_observations([observed])
    queue = DiscrepancyQueue(tmp_path / "audit.jsonl")
    assert queue.append(result) == "appended"
    raw = queue.path.read_bytes()
    assert json.loads(raw)["observations"][0]["evidence_ref"] == source
    assert queue.read() == [result] and queue.append(result) == "noop" and queue.path.read_bytes() == raw
    with pytest.raises(AccountingContractError, match="result_id conflict"):
        queue.append(dict(result, reason_codes=["different"]))
    assert queue.path.read_bytes() == raw
    queue.path.write_bytes(raw[:-1])
    with pytest.raises(AccountingContractError, match="truncated discrepancy queue"):
        queue.read()
