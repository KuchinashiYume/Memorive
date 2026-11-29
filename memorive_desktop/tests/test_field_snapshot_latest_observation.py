import pytest

from memorive.platform.jcs import typed_payload_hash
from memorive.research.ranking.source_snapshot import build_source_snapshot
from tests.modules.retrieval_weighting.test_formal_runtime import _load, BUILD_CUTOFF


@pytest.mark.parametrize("dates,newest", [
    (["2026-08-02T00:00:00Z", "2026-08-02T00:00:00.5Z"], "2026-08-02T00:00:00.5Z"),
    (["2026-08-02T00:01:00Z", "2026-08-02 23:00:00+00:00"], "2026-08-02 23:00:00+00:00"),
    (["2026-08-01T00:00:00Z", "2026-08-02T00:00:00Z"], "2026-08-02T00:00:00Z"),
    (["2026-08-02 00:00:00+00:00", "2026-08-02T00:00:00Z"], "2026-08-02T00:00:00Z"),
    ([], BUILD_CUTOFF),
])
def test_snapshot_reports_latest_observed_instant(dates, newest):
    records = _load("source_snapshot_public_safe.json")["records"][:len(dates)]
    metadata = _load("doc_type_metadata_public_safe.json")["records"][:len(dates)]
    for row, timestamp in zip(metadata, dates):
        row["observed_at"] = timestamp
        row["source_hash"] = typed_payload_hash({k: row[k] for k in ("source_ref", "observed_value", "observed_at")})
    snapshot = build_source_snapshot(records=records, doc_type_metadata=metadata,
                                     build_cutoff_at=BUILD_CUTOFF, public_safe=True)
    assert not snapshot["rejections"]
    assert {r["observed_at"] for r in snapshot["records"]} == set(dates)
    assert snapshot["observed_at"] == newest
