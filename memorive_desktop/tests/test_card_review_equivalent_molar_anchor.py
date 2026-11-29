"""An equivalent concentration in bound evidence rules out a missing-denominator finding."""
from types import SimpleNamespace
import pytest
from memorive.documents.card_review.transcription import _bind_batch_rows_to_exact_card_items


@pytest.mark.parametrize("other,conflict", [
    ("0.001 mol/L", False), ("1000 µmol/L", False), ("2 mmol/L", True), ("0.001 mol", True)
])
def test_compare_all_bound_quantities_before_marking_a_conflict(other, conflict):
    sources = {"a":"Quantity taken: 1 mmol.", "b":f"Additional observation: {other}."}
    subjects = {"by_field.method":SimpleNamespace(value_text="Concentration: 1 mmol/L.",
                                                  chunk_ids=["a","b"])}
    rows = _bind_batch_rows_to_exact_card_items([],subjects,sources)
    assert bool(rows) is conflict
    if rows:
        assert rows[0]["source_quote"] == "1 mmol"
        assert rows[0]["evidence_relation"] == "direct_conflict"
