"""A diagnostic reader and an ordinary WAL writer must each observe a whole committed job state."""
from concurrent.futures import ThreadPoolExecutor
import json
import sqlite3
import threading

import pytest

from memorive.platform.jobs.durable_store import DurableJobStore


def job(number):
    return {"job_id": "job-" + str(number), "attempt_id": "attempt-" + str(number),
            "version": 1, "control_state": "QUEUED"}


@pytest.mark.parametrize("operation", ["create-job", "enqueue-effect"])
def test_integrity_uses_one_committed_snapshot(tmp_path, monkeypatch, operation):
    database = tmp_path / "business.sqlite3"
    reader = DurableJobStore(database, owner_id="doctor")
    writer = DurableJobStore(database, owner_id="scheduler")
    writer.create_job(job(1))
    reached, committed = threading.Event(), threading.Event()
    open_reader = reader._connect

    def traced_reader():
        connection = open_reader()

        def at_query(sql):
            if sql.startswith("SELECT job_id, version, payload_json FROM jobs"):
                reached.set()
                committed.wait(timeout=8)

        connection.set_trace_callback(at_query)
        return connection

    monkeypatch.setattr(reader, "_connect", traced_reader)

    def commit():
        assert reached.wait(timeout=8)
        try:
            if operation == "create-job":
                writer.create_job(job(2))
            else:
                writer.enqueue_external_effect("job-1", effect_type="SYNTHETIC", payload={}, idempotency_key="first")
        finally:
            committed.set()

    with ThreadPoolExecutor(max_workers=1) as pool:
        change = pool.submit(commit)
        try:
            before = reader.integrity_report()
        finally:
            change.result(timeout=10)
    assert (before["status"], before["event_count"], before["job_count"], before["outbox_count"]) == ("PASS", 1, 1, 0)
    after = writer.integrity_report()
    expected = (2, 2, 0) if operation == "create-job" else (1, 1, 1)
    assert (after["event_count"], after["job_count"], after["outbox_count"]) == expected


def test_integrity_still_reads_old_outbox_payloads(tmp_path):
    database = tmp_path / "business.sqlite3"
    store = DurableJobStore(database, owner_id="doctor")
    store.create_job(job(1))
    store.enqueue_external_effect("job-1", effect_type="SYNTHETIC", payload={}, idempotency_key="first")
    with sqlite3.connect(database) as db:
        db.execute("UPDATE outbox SET record_json='{'")
    with pytest.raises(json.JSONDecodeError):
        store.integrity_report()
