import copy

import pytest

from memorive.research.reports import adapters, digest as reports


def event():
    record = {"ts": "2026-08-08T09:00:00+08:00", "module": "KNOWLEDGE_ADMISSION", "record_type": "reason",
              "event_category": "review_status", "data_id": "card-fixture", "from": "pending",
              "to": "active", "trigger": "我手动", "reason": "Source reviewed"}
    return adapters.adapt_record(record, source_system="KNOWLEDGE_ADMISSION",
        source_record_ref="source_snapshot/events.jsonl#line=1", source_content_hash="A" * 64)


def digest(snapshot):
    return reports.build_digest(snapshot, digest_kind="daily", window_start="2026-08-08T00:00:00+08:00",
        window_end="2026-08-09T00:00:00+08:00", cutoff_at="2026-08-09T00:30:00+08:00")


@pytest.mark.parametrize("source", ["digest", "event"])
@pytest.mark.parametrize("field", ["immutable_fields", "failure_semantics"])
def test_editing_one_generated_report_object_does_not_change_future_projections(source, field, monkeypatch):
    for module in (adapters, reports):
        monkeypatch.setattr(module, "IMMUTABLE_FIELDS", list(adapters.IMMUTABLE_FIELDS))
        monkeypatch.setattr(module, "FAILURE_SEMANTICS", dict(adapters.FAILURE_SEMANTICS))
    snapshot = {"events": [event()], "members": [], "manifest_sha256": "B" * 64, "issues": []}
    make = (lambda: digest(snapshot)) if source == "digest" else event
    expected = copy.deepcopy(make())
    row = make()["common_object"]["payload"][field]
    if isinstance(row, list):
        row.clear()
    else:
        row["ERROR"] = "changed by a consumer"
    assert make() == expected


def test_editing_returned_snapshot_member_does_not_change_input():
    snapshot = {"events": [event()], "members": [{"path": "source_snapshot/events.jsonl", "record_sha256": ["A" * 64]}],
                "manifest_sha256": "B" * 64, "issues": []}
    result = digest(snapshot)
    result["source_snapshot_refs"][0]["record_sha256"].clear()
    assert snapshot["members"][0]["record_sha256"] == ["A" * 64]


def test_late_event_source_references_remain_in_the_source_snapshot():
    from memorive.research.reports.canonical import parse_datetime
    from memorive.research.reports.policy import original_window_ref
    evt = event()
    evt["occurred_at"] = "2026-08-07T09:00:00+08:00"
    proof = {k: evt[k] for k in ("source_content_hash", "event_id", "occurred_at", "observed_at")}
    proof.update(original_cutoff_at="2026-08-08T00:30:00+08:00", original_digest_id="CD-original",
                 original_digest_raw_sha256="A" * 64, original_common_payload_hash="C" * 64,
                 authority_ref="fixture:prior", current_window_ref="daily:2026-08-08T00:00:00+08:00..2026-08-09T00:00:00+08:00",
                 original_window_ref=original_window_ref("daily", parse_datetime(evt["occurred_at"], field_name="occurred_at")))
    snapshot = {"events": [evt], "members": [], "issues": [], "manifest_sha256": "B" * 64}
    reference = copy.deepcopy(evt)
    out = reports.build_digest(snapshot, digest_kind="daily", window_start="2026-08-08T00:00:00+08:00",
        window_end="2026-08-09T00:00:00+08:00", cutoff_at="2026-08-09T00:30:00+08:00",
        historical_authority={evt["source_content_hash"]: proof})
    [late] = out["late_arrivals"]
    late["artifact_or_ledger_refs"].clear()
    late["evidence_refs"].clear()
    assert evt == reference
