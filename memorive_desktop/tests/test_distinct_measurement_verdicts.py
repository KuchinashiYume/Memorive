import pytest

from memorive.documents.card_review import apply_fact_verdicts, build_claim_evidence_view


@pytest.mark.parametrize("left,right,same", [
    ("The sensor recorded a signal of 12 units.", "The sensor recorded a signal of 18 units.", False),
    ("The sensor recorded a signal of 12 units.", "The sensor recorded a signal.", False),
    ("The sensor recorded a signal of 12 units.", "The sensor recorded a signal of 12 units again.", True),
    ("The sensor recorded a signal.", "The sensor recorded a signal again.", True),
])
def test_scoped_card_verdicts_preserve_measured_values(left, right, same):
    quote = left + " " + right
    anchor = {"chunk_id": "p#c1", "quote": quote}
    fields = ("key_results", "boundary_conditions")
    card = {"paper_id": "p", fields[0]: left, fields[1]: [right],
            "source_anchor": {"by_field": {field: [anchor] for field in fields}}}
    view = build_claim_evidence_view(card, [{"chunk_id": "p#c1", "paper_id": "p", "text": quote}], fields=fields)
    assert all(claim["mapping_status"] == "resolved" for claim in view["claims"])
    left_claim, right_claim = view["claims"]
    updated = apply_fact_verdicts(view, {left_claim["fact_id"]: "removed"})
    assert (right_claim["fact_id"] == left_claim["fact_id"]) == same, "measurement identity"
    assert updated["claims"][1]["verdict"] == ("removed" if same else "not_reviewed")
