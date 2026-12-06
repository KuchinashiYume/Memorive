from __future__ import annotations

import copy
import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from memorive.research.recommendations.candidate_review_cross_candidate_card_staging import CandidateCardStager, GuardDenied, canonical_sha256, file_sha256
REPO_ROOT = (Path(__file__).resolve().parents[3] / "source")
OLD_FIXTURES = REPO_ROOT / ".." / "tests" / "modules" / "research_recommendations" / "fixtures" / "p04_t07"
# The repository's own Discovery contracts.
CONTRACTS = Path(__file__).resolve().parents[4] / "contracts" / "Discovery_文献发现" / "10_模块契约"


def write_json(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def rebind_fixture_hashes(fixtures: Path, request: dict) -> None:
    """The fixture texts were edited for the rename after their hashes were recorded. Record
    them again along the chain the stager checks: source -> rights -> reservation, and the draft."""
    def path(key: str) -> Path:
        return fixtures / request[key]["relative_path"]

    request["source_fixture"]["sha256"] = file_sha256(path("source_fixture"))
    rights = json.loads(path("rights_fixture").read_text(encoding="utf-8"))
    rights["source_sha256"] = request["source_fixture"]["sha256"]
    write_json(path("rights_fixture"), rights)
    request["rights_fixture"]["sha256"] = file_sha256(path("rights_fixture"))
    reservation = json.loads(path("reservation_fixture").read_text(encoding="utf-8"))
    reservation["rights_receipt_hash"] = request["rights_fixture"]["sha256"]
    write_json(path("reservation_fixture"), reservation)
    request["card_draft_fixture"]["sha256"] = file_sha256(path("card_draft_fixture"))


def upstream_facts() -> dict:
    h = "A" * 64
    return {
        "data_contracts_source": {
            "source_observation_ids": ["observation://synthetic/t09/001"],
            "source_snapshot_hash": h,
            "external_request_receipt_ids": ["receipt://synthetic/t09/001"],
        },
        "service_contracts_identity": {
            "work_cluster_id": "P04-WORK-SYNTHETIC-001",
            "manifestation_id": "P04-MANI-SYNTHETIC-001",
            "primary_identifiers": ["DOI:10.99999/Integration.SYNTHETIC"],
            "identity_evidence_hash": h,
        },
        "configuration_relation_novelty": {
            "local_snapshot_id": "local_library_snapshot_0123456789abcdef01234567",
            "compared_local_paper_ids": ["PAPER:G1-RETRIEVAL"],
            "relation_types": ["TOPIC_SIMILAR"],
            "novelty_axes": {"library_new": "TRUE", "direction_new": "FALSE"},
            "evidence_hash": h,
        },
        "intake_selection": {
            "slate_id": "SLATE:Integration-SYNTHETIC",
            "position": 1,
            "channel": "CORE",
            "primary_direction_id": "DIRECTION:CORE",
            "reason_codes": ["SYNTHETIC_T09_SELECTION"],
            "ranking_evidence_ref": "fixture://discovery/t09/ranking/001",
            "slate_hash": h,
        },
        "verification_exposure_feedback": {
            "suppression_disposition": "ELIGIBLE_NOT_SUPPRESSED",
            "reason_code": "NO_MATCHING_HIGH_PRECISION_REJECTION",
            "direction_id": "DIRECTION:CORE",
            "direction_revision": "1",
            "exposure_or_decision_refs": ["fixture://discovery/t09/exposure/001"],
            "evidence_hash": h,
        },
    }


class RetrievalAuthoritySuccessorTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.root = Path(self._temp.name)
        self.fixtures = self.root / "fixtures"
        self.space = self.root / "candidate-space"
        self.fixtures.mkdir()
        for source in OLD_FIXTURES.iterdir():
            if source.is_file():
                # The files keep their development prefix; the fixtures name each other Memorive_*.
                (self.fixtures / source.name.replace("PR-OS_", "Memorive_", 1)).write_bytes(source.read_bytes())
        # The stager reads its contracts from <repo_root>/项目文档/Discovery_文献发现/10_模块契约, a
        # folder the repository does not have: it keeps them in contracts/Discovery_文献发现/10_模块契约.
        # The test puts the repository's copies where the stager looks; the path itself is a product issue.
        contracts = self.root / "repo" / "项目文档" / "Discovery_文献发现" / "10_模块契约"
        contracts.mkdir(parents=True)
        for token in ("FirstApprovalReceipt", "CandidateReviewEnvelope"):
            schema = next(CONTRACTS.glob(f"*_{token}_*r0.2.schema.json"))
            shutil.copyfile(schema, contracts / schema.name)

        self.request = json.loads(
            (self.fixtures / "Memorive_P04_T07_CROSS_BaseStagingRequest_fixture_candidate001.json").read_text(encoding="utf-8")
        )
        self.request["upstream_facts"] = upstream_facts()
        rebind_fixture_hashes(self.fixtures, self.request)
        source_sha = self.request["source_fixture"]["sha256"]
        approval = {
            "schema_version": "0.2",
            "receipt_id": "FIRST-APPROVAL-ACCEPTANCE-SYNTHETIC-001",
            "fixture_id": "ACCEPTANCE-FIRST-APPROVAL-001",
            "fixture_authority": "MEMORIVE_SELF_AUTHORED_PUBLIC_SAFE_SYNTHETIC",
            "candidate_id": self.request["candidate_id"],
            "work_cluster_id": self.request["work_cluster_id"],
            "manifestation_id": self.request["manifestation_id"],
            "candidate_revision": self.request["candidate_revision"],
            "source_revision": self.request["source_revision"],
            "direction_id": "DIRECTION:CORE",
            "approved_input_hash": canonical_sha256(self.request["upstream_facts"]),
            "approval_text_sha256": hashlib.sha256(b"synthetic Integration approval").hexdigest().upper(),
            "decided_by": "TEST_ONLY_SYNTHETIC_HUMAN_A",
            "authority_class": "TEST_ONLY_NON_AUTHORITATIVE",
            "evidence_refs": [
                "fixture://discovery/t09/intake/slate",
                "fixture://discovery/t09/verification/suppression",
                "fixture://discovery/t09/input-manifest",
            ],
            "decision_status": "APPROVED_FOR_CARD_STAGING",
            "revoked": False,
            "revoked_at": None,
            "revocation_ref": None,
            "issued_at": "2026-08-11T00:00:00+09:00",
            "expires_at": "2099-12-31T23:59:59+09:00",
            "approved_source_sha256": source_sha,
            "scope": "PURE_OFFLINE_A0_SYNTHETIC_CARD_STAGING_ONLY",
        }
        approval["content_hash"] = canonical_sha256(approval)
        approval_path = self.fixtures / "Memorive_P04_T09_CROSS_FirstApprovalReceipt_fixture_candidate001.json"
        write_json(approval_path, approval)
        self.request["first_approval_fixture"] = {
            "relative_path": approval_path.name,
            "sha256": file_sha256(approval_path),
        }
        reservation_path = self.fixtures / "Memorive_P04_T07_CROSS_PaperIdentityReservationReceipt_fixture_candidate001.json"
        reservation = json.loads(reservation_path.read_text(encoding="utf-8"))
        reservation["first_approval_receipt_hash"] = file_sha256(approval_path)
        write_json(reservation_path, reservation)
        self.request["reservation_fixture"]["sha256"] = file_sha256(reservation_path)
        self.stager = CandidateCardStager(
            space_root=self.space,
            fixture_root=self.fixtures,
            repo_root=self.root / "repo",
        )

    def tearDown(self) -> None:
        self._temp.cleanup()

    def test_r02_receipt_and_envelope_bind_full_lineage(self) -> None:
        result = self.stager.stage(copy.deepcopy(self.request))
        bundle = Path(result["manifest_path"]).parent
        envelope = json.loads((bundle / "candidate_review_envelope.json").read_text(encoding="utf-8"))
        manifest = json.loads((bundle / "bundle_manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(envelope["schema_version"], "0.2")
        self.assertEqual(envelope["upstream_facts"], self.request["upstream_facts"])
        self.assertEqual(
            envelope["receipt_bindings"]["first_approval_receipt_sha256"],
            manifest["bindings"]["first_approval_receipt_sha256"],
        )
        self.assertEqual(self.stager.verify_bundle(bundle)["bundle_sha256"], result["bundle_sha256"])

    def test_approved_input_hash_drift_fails_closed(self) -> None:
        approval_path = self.fixtures / self.request["first_approval_fixture"]["relative_path"]
        approval = json.loads(approval_path.read_text(encoding="utf-8"))
        approval["approved_input_hash"] = "B" * 64
        approval["content_hash"] = canonical_sha256({key: value for key, value in approval.items() if key != "content_hash"})
        write_json(approval_path, approval)
        self.request["first_approval_fixture"]["sha256"] = file_sha256(approval_path)
        with self.assertRaisesRegex(GuardDenied, "approved DataContracts-Verification facts hash differs"):
            self.stager.preflight(copy.deepcopy(self.request))

    def test_direction_mismatch_fails_closed(self) -> None:
        value = copy.deepcopy(self.request)
        value["upstream_facts"]["verification_exposure_feedback"]["direction_id"] = "DIRECTION:OTHER"
        with self.assertRaisesRegex(GuardDenied, "Intake/Verification direction differs"):
            self.stager.preflight(value)


if __name__ == "__main__":
    unittest.main()
