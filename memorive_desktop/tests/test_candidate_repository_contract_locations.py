import json
from pathlib import Path

import pytest

from memorive.research.recommendations.candidate_review_cross_candidate_card_staging import CandidateCardStager, GuardDenied
from memorive.research.recommendations.knowledge_promotion_cross_atomic_card_promotion import (
    AtomicCardPromotionCoordinator, FAILURE_RECEIPT_SCHEMA, PromotionError,
)


@pytest.mark.parametrize("kind", ["staging", "promotion"])
@pytest.mark.parametrize("layout", ["contracts", "项目文档", "ambiguous"])
def test_discovery_schema_lookup_supports_repository_and_legacy_layouts(tmp_path, kind, layout):
    folder = tmp_path / ("项目文档" if layout == "ambiguous" else layout) / "Discovery_文献发现" / "10_模块契约"
    folder.mkdir(parents=True)
    token = "FirstApprovalReceipt" if kind == "staging" else "PromotionFailureReceipt"
    revision = "r0.2" if kind == "staging" else "r0.1"
    schema = {"type": "object", "required": ["example"]}
    for prefix in (["one", "two"] if layout == "ambiguous" else ["one"]):
        (folder / f"{prefix}_{token}_{revision}.schema.json").write_text(json.dumps(schema), encoding="utf-8")
    def use():
        if kind == "staging":
            stager = CandidateCardStager(space_root=tmp_path / "space", fixture_root=tmp_path / "inputs", repo_root=tmp_path)
            stager._validate_contract(token, revision, {"example": True})
        else:
            coord = AtomicCardPromotionCoordinator(run_root=tmp_path / "run", repo_root=tmp_path,
                contract_root=tmp_path, protected_roots=(), event_time="2026-01-01T00:00:00Z")
            coord._validate_schema(FAILURE_RECEIPT_SCHEMA, {"example": True})
    if layout == "ambiguous":
        with pytest.raises((GuardDenied, PromotionError)):
            use()
    else:
        try:
            use()
        except (GuardDenied, PromotionError):
            pytest.fail("declared repository schema location is unavailable")
