"""The fault report compares the same durable job before and after each controlled fault."""
import asyncio

import pytest

from memorive.desktop.harness.faults import run_fault_matrix
from memorive.desktop.harness.fixture import build_isolated_fixture
from memorive.desktop.service.facade import ApplicationFacade
from memorive.platform.jobs.durable_store import DurableJobStore


@pytest.mark.parametrize("duplicate_ok", [True, False])
def test_fault_matrix_does_not_compare_a_window_projection_to_a_database_row(tmp_path, duplicate_ok):
    fixture = build_isolated_fixture(tmp_path / "profile")
    store = DurableJobStore(fixture.database_path, owner_id="matrix-test")
    facade = ApplicationFacade(store)
    handle = facade.start_job(fixture.request(), "matrix-example")
    job = handle["job_id"]
    facade.mark_running(job, expected_version=1)
    durable = store.read_job(job)
    assert "node_progress_live" in facade.get_job(job) and "node_progress_live" not in durable

    class LocalService:
        restart_count = 0

        async def call(self, method, params):
            assert method == "get_job"
            return facade.get_job(**params)

        async def restart(self):
            self.restart_count += 1

    result = asyncio.run(run_fault_matrix(
        fixture=fixture, facade=facade, store=store, service=LocalService(), job_id=job,
        fault_root=tmp_path / "faults", duplicate_receipt_exact=duplicate_ok,
        duplicate_event_count_stable=True,
    ))
    assert store.read_job(job) == durable and result["primary_state_exact"]
    assert result["denominator_exact"] and result["fault_count"] == 9
    failed = [row["fault"] for row in result["rows"] if not row["checks_pass"]]
    assert failed == ([] if duplicate_ok else ["DUPLICATE_COMMAND"])
    assert result["status"] == ("PASS" if duplicate_ok else "FAIL")
