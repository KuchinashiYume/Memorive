from copy import deepcopy

import pytest

from memorive.documents.card_review import research_handoff_cross_analysis_review as review
from tests.modules.evidence_review import test_analysis_review as fixtures


@pytest.mark.parametrize("deleted,unresolved", [((1,), (2,)), ((2,10), ()), ((), (2,10)), ((10,), (2,)),
                                                ((), (1,)), ((1,), ())])
def test_both_omission_stages_remove_only_the_named_claims(deleted, unresolved):
    analysis = fixtures._analysis()
    items = analysis["sections"][0]["items"]
    for index in range(len(items), 13):
        items.append(dict(deepcopy(items[-1]), item_id=f"extra-{index}", statement=f"Synthetic claim {index}"))
    before = deepcopy(analysis)
    ids = [item["item_id"] for item in items]
    dropped = {ids[i] for i in deleted}
    undecided = {ids[i] for i in unresolved}
    calls = []
    def review_call(payload):
        contract = payload["memorive_contract"]
        calls.append(contract["mode"])
        if "view" in contract:
            value = fixtures._full_review(contract["view"])
            for row in value["claim_reviews"]:
                if row["claim_id"].removeprefix("section_item:") in dropped | undecided:
                    row.update(status="REPAIR_REQUIRED", severity="major", reason="evidence incomplete")
        else:
            delta = contract["delta_view"]
            value = {"schema_version": review.DELTA_REVIEW_VERSION, "review_mode": "DELTA",
                     "source_artifact_sha256": delta["source_artifact_sha256"], "candidate_artifact_sha256": delta["candidate_artifact_sha256"],
                     "target_reviews": []}
            for target in delta["targets"]:
                unresolved_here = target["claim_id"].removeprefix("section_item:") in undecided
                value["target_reviews"].append({"target_id": target["target_id"], "evidence_source_ids": [],
                         "status": "UNRESOLVED" if unresolved_here else "RESOLVED", "reason": "still unsupported" if unresolved_here else ""})
        return fixtures._provider_response(value, provider="deepseek", model="deepseek-v4-pro")
    def repair_call(payload):
        bundle = payload["memorive_contract"]["repair_bundle"]
        calls.append("repair")
        value = {"schema_version":review.REPAIR_VERSION, "source_artifact_sha256":bundle["source_artifact_sha256"],
                 "repairs":[{"target_id":t["target_id"],"finding_ids":t["finding_ids"],"reason":"scoped response","replacement":None,
                            "action":"delete" if t["claim_id"].removeprefix("section_item:") in dropped else "no_change"}
                            for t in bundle["targets"]]}
        return fixtures._provider_response(value, provider="anthropic",model="claude-sonnet-5")
    result = review.run_cross_analysis_review_closure(analysis=analysis, evidence_snippets=fixtures._snippets(analysis),
             expected_primary_question=analysis["primary_question"],review_call=review_call,repair_call=repair_call)
    assert calls == ["FULL","repair","DELTA"] and analysis == before
    assert result.status == review.PASS_WITH_OMISSIONS
    assert {r["claim_id"].removeprefix("section_item:") for r in result.tombstones} == dropped | undecided
    expected = deepcopy(before)
    expected["sections"][0]["items"] = [r for r in items if r["item_id"] not in dropped | undecided]
    assert result.final_artifact == expected, "omission removed a different claim from the tombstone"
