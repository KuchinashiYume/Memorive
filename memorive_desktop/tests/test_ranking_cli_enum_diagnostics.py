import json

import pytest
from memorive.research.ranking import cli
from tests.modules.retrieval_weighting.test_formal_runtime import BUILD_CUTOFF, _governed_run_root


@pytest.mark.parametrize("field", ["operation", "fail_at"])
@pytest.mark.parametrize("invalid", [[], {}, "unknown"])
def test_cli_returns_governed_error_receipt_for_an_invalid_enum(field, invalid):
    with _governed_run_root("enum") as root:
        (root / "10_candidate").mkdir()
        request = ({"operation": invalid} if field == "operation" else
                   {"operation": "migrate", "fail_at": invalid, "records": [], "profile": {},
                    "index_identity": {"build_cutoff_at": BUILD_CUTOFF}, "previous_locator": None,
                    "source_snapshot": {}, "active_index_baseline": {}, "candidate_relative_path": "10_candidate/new"})
        source = root / "request.json"
        output = root / "receipt.json"
        source.write_text(json.dumps(request), encoding="utf8")
        code = cli.main(["--root", str(root), "--input", str(source), "--output", str(output),
                         "--cutoff", BUILD_CUTOFF])
        assert code == 2
        receipt = json.loads(output.read_bytes())
        assert receipt["verification_result"] == "ERROR" and receipt["activation"] is False
        assert receipt["issue"]["code"] == "BLOCKED_FIELD_CONTRACT_CONFLICT"
        assert field in receipt["issue"]["message"]
        assert not (root / "10_candidate" / "new").exists()
