import pytest

from memorive.research.retrieval.ownership import OwnershipAssertion, OwnershipGuard, stable_sha256


@pytest.mark.parametrize("kind", ["iterator", "source_edit", "stable"])
@pytest.mark.parametrize("blocked", [False, True])
def test_receipt_body_reproduces_its_id_after_consuming_input(kind, blocked):
    value = {} if blocked else OwnershipGuard.bind_assertion(OwnershipAssertion(
        "a1", "paper-1", "self", 1, "card:1", "2026-01-01"))
    chain = {"blocks": [{"ref": "block:original"}]}
    labels = ["first", "second"]
    checks = iter(labels) if kind == "iterator" else labels
    receipt = OwnershipGuard.propagation_receipt(value, subject_chain=chain, checks=checks)
    if kind == "source_edit":
        chain["blocks"][0]["ref"] = "block:later"
    body = receipt.to_dict()
    key = body.pop("receipt_id")
    assert key == "OPR-" + stable_sha256(body).removeprefix("sha256:")[:24], "receipt and digest disagree"
    assert receipt.checks == tuple(labels) and receipt.subject_chain["blocks"][0]["ref"] == "block:original"
    assert (receipt.result == "BLOCKED") is blocked
