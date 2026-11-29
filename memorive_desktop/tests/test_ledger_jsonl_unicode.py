"""Unicode separators inside JSON strings are data even when written without ASCII escaping."""
import json

import pytest

from memorive.models.channels.store import ChannelLedgerStore
from memorive.models.channels import store as channel_store
from memorive.platform.ledger import recovery
from memorive.platform.ledger.errors import CorruptLedgerError, TruncatedLedgerError
from memorive.platform.ledger.store import LedgerStore
from tests.modules.run_ledger.common import attempt_record


@pytest.mark.parametrize("separator", ["\u0085", "\u2028", "\u2029"])
def test_ledger_can_read_and_idempotently_resubmit_its_own_row(tmp_path, separator):
    store = LedgerStore(tmp_path / "run")
    row = attempt_record(paper_id="Plot" + separator + "caption")
    assert store.append(row) == "appended"
    annual, = store.root.glob("*.jsonl")
    before = annual.read_bytes()
    assert separator.encode() in before and before.endswith(b"\n")
    assert store.attempts() == [row]
    assert store.append(row) == "noop" and annual.read_bytes() == before
    assert not store.corruption_evidence_root.exists()


def test_preexisting_v1_with_crlf_and_separators_is_readable(tmp_path):
    row = attempt_record(paper_id="old\u2028paper")
    row.pop("record_type")
    row["schema_version"] = "1.0"
    path = tmp_path / "2026.jsonl"
    path.write_bytes(json.dumps(row, ensure_ascii=False).encode() + b"\r\n")
    assert LedgerStore(tmp_path).read_records() == [row]


def test_recovery_classifies_the_same_valid_file_before_lease_repair(tmp_path):
    (tmp_path / recovery.SANDBOX_MARKER_NAME).write_bytes(recovery.SANDBOX_MARKER_BYTES)
    root = tmp_path / "ledger"
    root.mkdir()
    row = attempt_record(paper_id="a\u2029b")
    encoded = json.dumps(row, ensure_ascii=False).encode() + b"\n"
    (root / "2026.jsonl").write_bytes(encoded)
    manager = recovery.RecoveryManager(root, sandbox_root=tmp_path, writer_protocol_epoch="KERNEL_LOCK_ONLY")
    status = manager.classify()
    assert (status["classification"], status["recoverable"]) == ("RECOVERABLE_METADATA_DAMAGE", True)
    assert (root / "2026.jsonl").read_bytes() == encoded


def test_channel_ledger_can_read_its_checksummed_handoff(tmp_path):
    from tests.modules.run_ledger.test_channel_evidence import CORE_SCHEMA, TS, ChannelAttemptBuilder, binding, successful_handoff
    (tmp_path / channel_store.SANDBOX_MARKER_NAME).write_bytes(channel_store.SANDBOX_MARKER_BYTES)
    store = ChannelLedgerStore(tmp_path / "channel", sandbox_root=tmp_path)
    handoff = successful_handoff()
    source = binding("NON_MODEL_LOCAL", handoff)
    source["source_evidence_refs"] = ["fixture://plot\u2028caption"]
    row = ChannelAttemptBuilder(CORE_SCHEMA, clock=lambda: TS).build(handoff, source)
    assert store.append(row) == "appended"
    assert store.attempts() == [row]
    assert store.append(row) == "noop"


@pytest.mark.parametrize(("tail", "expected"), [(b"{bad}\r\n", CorruptLedgerError), (b"{", TruncatedLedgerError)])
def test_a_genuinely_damaged_record_still_stops_reading(tmp_path, tail, expected):
    row = attempt_record()
    path = tmp_path / "2026.jsonl"
    before = json.dumps(row).encode() + b"\r\n" + tail
    path.write_bytes(before)
    with pytest.raises(expected) as caught:
        LedgerStore(tmp_path).read_records()
    assert caught.value.ledger_path == path and path.read_bytes() == before
    if expected is CorruptLedgerError:
        assert "line 2" in str(caught.value)
