import hashlib
import json
from pathlib import Path

import pytest

from memorive.research.recommendations.candidate_review_cross_candidate_card_staging import CandidateCardStager, GuardDenied


@pytest.mark.parametrize("label", ["draft", "approval", "rights", "reservation", "unchanged", "bad_hash", "list"])
def test_candidate_inputs_parse_the_verified_revision(tmp_path, monkeypatch, label):
    source = tmp_path / "input.json"
    raw = b"[]" if label == "list" else json.dumps({"role": label, "revision": 1}).encode()
    source.write_bytes(raw)
    descriptor = {"relative_path": source.name, "sha256": hashlib.sha256(raw).hexdigest().upper()}
    if label == "bad_hash":
        descriptor["sha256"] = "0" * 64
    expected_change = label in {"draft", "approval", "rights", "reservation"}
    original_read = Path.read_bytes
    def replace_after_read(path):
        data = original_read(path)
        if path == source and expected_change:
            source.write_bytes(json.dumps({"role": label, "revision": 2}).encode())
        return data
    monkeypatch.setattr(Path, "read_bytes", replace_after_read)
    stager = CandidateCardStager(space_root=tmp_path / "staging", fixture_root=tmp_path, repo_root=tmp_path)
    if label in {"bad_hash", "list"}:
        with pytest.raises(GuardDenied) as caught:
            stager._load_fixture(descriptor, missing_code="MISSING")
        assert caught.value.code == ("FIXTURE_INVALID" if label == "list" else "FIXTURE_HASH_MISMATCH")
    else:
        path, value = stager._load_fixture(descriptor, missing_code="MISSING")
        assert path == source and value == {"role": label, "revision": 1}, "verified fixture revision"
