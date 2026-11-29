"""Read all valid JSON string characters without interrupting the migration receipt chain."""
import pytest

from memorive.documents.registry import migration_contracts as contracts


def record(receipt_id, previous, notes):
    return contracts.validate_receipt_record({
        "receipt_schema_version":contracts.RECEIPT_SCHEMA_VERSION,
        "receipt_id":receipt_id, "batch_id":"synthetic", "item_id":"item1", "item_order":1,
        "recorded_at":"2026-01-01T00:00:00Z", "phase":"ITEM_PREPARED",
        "manifest_sha256":"A"*64, "item_sha256":"B"*64, "target_baseline_sha256":"C"*64,
        "outcome":None, "disposition":None, "event_id":None, "proof":{"notes":notes},
        "recovery_class":None, "error_code":None, "previous_receipt_sha256":previous,
    })


@pytest.mark.parametrize("separator", [b"\n",b"\r\n",b"\r"])
def test_unicode_proof_round_trips_with_physical_record_delimiters(tmp_path, separator):
    first = record("r1", None, "line\u2028paragraph\u2029next\u0085end")
    encoded = contracts.canonical_bytes(first)
    second = record("r2", contracts.sha256_bytes(encoded), "final")
    raw = encoded[:-1] + separator + contracts.canonical_bytes(second)
    path = tmp_path / "receipts.jsonl"
    path.write_bytes(raw)
    assert contracts.load_jsonl_receipts(path) == [first,second]
    assert path.read_bytes() == raw


@pytest.mark.parametrize(("suffix","code"), [(b"invalid\n","RECEIPT_INVALID_JSON"),
                                           (b"\n","RECEIPT_INVALID_JSON"),(b"bad","RECEIPT_TRUNCATED")])
def test_physical_diagnostic_after_unicode_text(tmp_path, suffix, code):
    path = tmp_path / "receipts.jsonl"
    path.write_bytes(contracts.canonical_bytes(record("r1",None,"a\u2028b")) + suffix)
    with pytest.raises(contracts.MigrationContractError) as captured:
        contracts.load_jsonl_receipts(path)
    assert captured.value.code == code
    if code == "RECEIPT_INVALID_JSON":
        assert "line 2" in str(captured.value)


def test_valid_text_does_not_mask_a_broken_chain(tmp_path):
    first = record("r1",None,"a\u0085b")
    second = record("r2","D"*64,"final")
    path = tmp_path / "receipts.jsonl"
    path.write_bytes(contracts.canonical_bytes(first) + contracts.canonical_bytes(second))
    with pytest.raises(contracts.MigrationContractError) as captured:
        contracts.load_jsonl_receipts(path)
    assert captured.value.code == "RECEIPT_CHAIN_BROKEN"
