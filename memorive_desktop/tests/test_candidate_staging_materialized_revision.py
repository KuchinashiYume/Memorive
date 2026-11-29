import json
from pathlib import Path

import pytest

from tests.modules.research_recommendations import test_candidate_staging_authority as data
from memorive.research.recommendations.candidate_review_cross_candidate_card_staging import GuardDenied


@pytest.mark.parametrize("role", ["source_fixture", "reservation_fixture", "first_approval_fixture", "rights_fixture", None])
def test_stage_binds_copied_inputs_and_receipts_to_the_preflight(monkeypatch, role):
    case = data.RetrievalAuthoritySuccessorTests()
    case.setUp()
    try:
        stager = case.stager
        original = stager.preflight
        def preflight(request):
            result = original(request)
            if role:
                path = case.fixtures / request[role]["relative_path"]
                path.write_bytes(path.read_bytes() + b"\n")
            return result
        monkeypatch.setattr(stager, "preflight", preflight)
        if role in {"source_fixture", "reservation_fixture"}:
            try:
                stager.stage(case.request)
            except GuardDenied as exc:
                assert exc.code == "FIXTURE_HASH_MISMATCH" and stager.counters.materializations == 0
                return
            pytest.fail("staged a different input revision")
        result = stager.stage(case.request)
        manifest = json.loads(Path(result["manifest_path"]).read_text("utf-8"))
        for key, field in [("source_fixture", "source_sha256"), ("first_approval_fixture", "first_approval_receipt_sha256"),
                           ("rights_fixture", "rights_receipt_sha256"), ("reservation_fixture", "paper_identity_reservation_receipt_sha256")]:
            assert manifest["bindings"][field] == case.request[key]["sha256"], "staged a different input revision"
    finally:
        case.tearDown()
