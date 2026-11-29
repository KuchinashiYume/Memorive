from copy import deepcopy

import pytest

from memorive.research.ranking.retrieval_calibration_block_role_calibration import BlockRoleCalibrationPolicy
from memorive.research.retrieval.retrieval_calibration.pre_rerank_snapshot import restore_snapshot, verify_snapshot
from memorive.research.retrieval.retrieval_calibration.profile_compare import run_profile
from tests.modules.retrieval.test_profiles import QUERY, ROWS, Retrieval_SHA


@pytest.mark.parametrize("profile", ["BASELINE_DISTANCE_OFF", "STRUCTURE_ONLY_SHADOW",
                                      "RERANK_ONLY_SHADOW", "STRUCTURE_PLUS_RERANK_SHADOW"])
def test_profile_returns_a_restorable_input_snapshot(profile):
    rows = [dict(row, channels={"tags": ["source"]}) for row in deepcopy(ROWS)]
    before = deepcopy(rows)
    options = {"score_rows": [{"index": i, "score": .1 * i} for i in range(len(rows))]} if "RERANK" in profile else {}
    output = run_profile(QUERY, rows, profile,
                         policy=BlockRoleCalibrationPolicy(retrieval_terminal_sha256=Retrieval_SHA), **options)
    snapshot = output["snapshot"]
    restored = restore_snapshot(snapshot)
    assert not any("final_rank" in row for row in restored)
    assert [r["final_rank"] for r in output["candidates"]] == [1, 2, 3, 4]
    output["candidates"][0]["channels"]["tags"].append("edited")
    assert all(r["channels"]["tags"] == ["source"] for r in restored)
    assert verify_snapshot(snapshot, restored) and rows == before
