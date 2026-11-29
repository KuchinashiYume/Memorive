from pathlib import Path

import pytest

from memorive.research.ranking import candidate_index, migration
from memorive.research.ranking.errors import IdentityConflict
from tests.modules.retrieval_weighting.test_formal_runtime import _absent_baseline, _bundle, _governed_run_root


@pytest.mark.parametrize("replace,lowercase", [(False, False), (True, False), (False, True)])
def test_previous_rows_drive_receipt_only_when_bound_to_locator(monkeypatch, replace, lowercase):
    bundle = _bundle()
    with _governed_run_root("predecessor") as root:
        args = (bundle["records"], bundle["profile"], bundle["identity"])
        options = {"owned_root": root, "source_snapshot": bundle["snapshot"], "active_index_baseline": _absent_baseline(root)}
        prior = candidate_index.build_candidate_index(*args, root / "prior", **options)
        if lowercase:
            prior["manifest_sha256"] = prior["manifest_sha256"].lower()
        path = root / "prior" / "records.jsonl"
        original_bytes = path.read_bytes()
        original_validate = migration.validate_locator
        switched = False
        def validate(locator, boundary):
            nonlocal switched
            result = original_validate(locator, boundary)
            if replace and not switched and result["root"] == prior["root"]:
                switched = True
                path.write_bytes(original_bytes.splitlines(keepends=True)[0])
            return result
        monkeypatch.setattr(migration, "validate_locator", validate)
        real_read = Path.read_bytes
        def read(file):
            data = real_read(file)
            if file == path and replace and switched and data != original_bytes:
                path.write_bytes(original_bytes)
            return data
        monkeypatch.setattr(Path, "read_bytes", read)
        if replace:
            with pytest.raises(IdentityConflict, match="previous candidate records"):
                migration.migrate_candidate(*args, root / "after", previous_locator=prior, **options)
            assert switched and not (root / "after").exists()
        else:
            result = migration.migrate_candidate(*args, root / "after", previous_locator=prior, **options)
            assert result["predecessor_record_count"] == len(bundle["records"])
        assert path.read_bytes() == original_bytes
