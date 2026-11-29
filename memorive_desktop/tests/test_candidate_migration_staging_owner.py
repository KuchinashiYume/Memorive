from concurrent.futures import ThreadPoolExecutor
from threading import Event, local

import pytest

from memorive.research.ranking import candidate_index, migration
from memorive.research.ranking.locator import validate_locator
from tests.modules.retrieval_weighting.test_formal_runtime import _absent_baseline, _bundle, _governed_run_root


@pytest.mark.parametrize("loser_point", [None, "after_snapshot"])
def test_concurrent_rollback_leaves_winning_migration_intact(monkeypatch, loser_point):
    bundle = _bundle()
    winner_staged, loser_ready, release = Event(), Event(), Event()
    role = local()
    real = migration._fail_if_requested
    def pause(fail_at, point):
        if point == "after_snapshot":
            if role.name == "winner":
                assert loser_ready.wait(30)
            else:
                loser_ready.set()
                assert winner_staged.wait(30)
        if point == "after_staging_create" and role.name == "winner":
            winner_staged.set()
            assert release.wait(30)
        return real(fail_at, point)
    monkeypatch.setattr(migration, "_fail_if_requested", pause)
    with _governed_run_root("overlap") as root, ThreadPoolExecutor(2) as pool:
        destination = root / "candidate"
        staging = root / ".candidate.migration-staging"
        def run(name, fail_at=None):
            role.name = name
            try:
                return migration.migrate_candidate(bundle["records"], bundle["profile"], bundle["identity"], destination,
                    owned_root=root, source_snapshot=bundle["snapshot"], active_index_baseline=_absent_baseline(root),
                    fail_at=fail_at)
            except migration.MigrationFailure as exc:
                return exc.receipt
        winner = pool.submit(run, "winner")
        loser = pool.submit(run, "loser", loser_point)
        try:
            failed = loser.result(timeout=60)
            assert winner_staged.is_set() and loser_ready.is_set()
            assert failed["failure_type"] == ("FileExistsError" if loser_point is None else "InjectedMigrationFailure")
            preserved = staging.is_dir()
        finally:
            release.set()
        successful = winner.result(timeout=60)
        assert preserved and successful["verification_result"] == "PASS"
        assert not staging.exists()
        assert validate_locator(successful["locator"], root)["root"] == str(destination)


def test_partial_owned_publication_is_rolled_back(tmp_path, monkeypatch):
    bundle = _bundle()
    real = candidate_index._write_exclusive
    def fail(path, data):
        if path.name == candidate_index.MARKER_FILE:
            raise OSError("synthetic failure")
        return real(path, data)
    monkeypatch.setattr(candidate_index, "_write_exclusive", fail)
    with _governed_run_root("rollback") as root:
        destination = root / "candidate"
        with pytest.raises(migration.MigrationFailure) as caught:
            migration.migrate_candidate(bundle["records"], bundle["profile"], bundle["identity"], destination,
                owned_root=root, source_snapshot=bundle["snapshot"], active_index_baseline=_absent_baseline(root))
        assert caught.value.receipt["owned_staging_removed"]
        assert not destination.exists() and not (root / ".candidate.migration-staging").exists()
