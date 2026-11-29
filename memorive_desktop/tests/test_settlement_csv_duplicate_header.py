"""An ambiguous settlement column cannot decide a monetary reconciliation."""
import csv

import pytest

from memorive.models.gateway.accounting import AccountingContractError, reconcile_observations
from memorive.models.gateway.accounting.adapters import load_csv_observations


@pytest.mark.parametrize("duplicate", [True, False])
def test_csv_amount_is_never_silently_selected_from_two_columns(tmp_path, duplicate):
    path = tmp_path / "submitted.csv"
    fields = ["observation_id", "attempt_id", "axis", "status", "requested_model", "returned_model",
              "model_alias_binding_ref", "currency", "evidence_ref", "amount"]
    with path.open("w", newline="", encoding="utf8") as stream:
        writer = csv.writer(stream)
        writer.writerow(fields + (["amount"] if duplicate else []))
        for axis, ref, first in [("LOCAL_ESTIMATE", "local", "1.00"), ("UPSTREAM_COST", "upstream", "2.00")]:
            writer.writerow([ref, "attempt", axis, "OBSERVED", "model", "model", "binding", "TEST",
                             "line 1,\nline 2", first] + (["3.00"] if duplicate else []))
    original = path.read_bytes()
    if duplicate:
        with pytest.raises(AccountingContractError, match="duplicate settlement CSV column"):
            rows = load_csv_observations(path, allowed_root=tmp_path)
            observed = reconcile_observations(rows)
            pytest.fail(f"Selected ambiguous amounts and reconciled as {observed['reconciliation_status']}")
    else:
        rows = load_csv_observations(path, allowed_root=tmp_path)
        assert [row.amount for row in rows] == ["1.00", "2.00"]
        assert [row.evidence_ref for row in rows] == ["line 1,\nline 2"] * 2
        assert reconcile_observations(rows)["reconciliation_status"] == "MISMATCH_PENDING"
    assert path.read_bytes() == original
