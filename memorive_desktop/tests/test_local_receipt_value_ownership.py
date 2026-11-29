"""Changing a receipt returned to a broker caller cannot change the recorded attempt."""
from dataclasses import replace

import pytest

from memorive.models.gateway.local_capability import ExecutionStatus, LocalExecutionReceipt, LogicalRole, ReceiptLedger
from memorive.models.gateway.local_capability.contracts import canonical_sha256
from memorive.models.gateway.local_capability.errors import ReceiptConflict


def receipt(key):
    return LocalExecutionReceipt(
        receipt_id=key, request_id=key, attempt=1, logical_role=LogicalRole.LOCAL_ANALYSIS,
        profile_id="example", requested_runtime="synthetic", actual_runtime=None,
        requested_model="example", actual_model=None, manifest_id="manifest",
        started_at="2026-06-01T00:00:00Z", ended_at="2026-06-01T00:00:01Z",
        latency_ms=1000, metrics={"tokens": 3}, resource_peaks={"ram_mib": 7},
        schema_verdict="PASS", quality_verdict="PASS_OFFLINE_CONTRACT_ONLY",
        zero_egress_verdict="PASS_OFFLINE_NO_RUNTIME", output_locator=None, output_sha256=None,
        error_class=None, fallback_path=None, final_status=ExecutionStatus.COMPLETED,
    )


@pytest.mark.parametrize("source", ["record", "get", "all"])
def test_ledger_owns_its_measurements_across_reads(source):
    ledger = ReceiptLedger()
    initial = receipt("example")
    digest = ledger.record(initial)
    observed = {"record": initial, "get": ledger.get("example"), "all": tuple(ledger.all())[0]}[source]
    observed.metrics["tokens"] = 999
    observed.resource_peaks["ram_mib"] = 0
    stored = ledger.get("example")
    assert stored == receipt("example")
    assert canonical_sha256(stored) == ledger.hash_for("example") == digest
    assert ledger.record(receipt("example")) == digest
    with pytest.raises(ReceiptConflict):
        ledger.record(replace(stored, latency_ms=1))
    assert ledger.get("example") == stored and len(ledger) == 1


def test_absent_receipts_and_stable_order():
    ledger = ReceiptLedger()
    assert ledger.get("absent") is None and ledger.hash_for("absent") is None
    for key in ("z", "a"):
        ledger.record(receipt(key))
    assert [r.receipt_id for r in ledger.all()] == ["a", "z"]
