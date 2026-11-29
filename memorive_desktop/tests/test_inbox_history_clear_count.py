from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import sqlite3
import threading

import pytest

from memorive.documents.inbox import InboxController
from memorive.documents.inbox.store import InboxStore


@pytest.mark.parametrize("initial,concurrent", [(0, True), (2, True), (0, False), (2, False)])
def test_session_close_reports_the_rows_it_actually_cleared(tmp_path, monkeypatch, initial, concurrent):
    inbox = InboxController(source_roots=[tmp_path], data_root=tmp_path/"inbox", include_sample_projection=False)
    store = inbox.store
    independent = InboxStore(store.database_path)
    for i in range(initial):
        store.create_operation({"operation_id": str(i), "state": "APPLIED"})
    about_to_delete = threading.Event()
    inserted = threading.Event()
    class Connection(sqlite3.Connection):
        def execute(self, sql, *params):
            if concurrent and sql.strip().upper() == "DELETE FROM OPERATIONS":
                about_to_delete.set()
                assert inserted.wait(10)
            return super().execute(sql, *params)
    def connect():
        db = sqlite3.connect(store.database_path, factory=Connection)
        db.row_factory = sqlite3.Row
        return db
    def writer():
        assert about_to_delete.wait(10)
        try:
            independent.create_operation({"operation_id": "later", "state": "APPLIED"})
        finally:
            inserted.set()
    monkeypatch.setattr(store, "_connect", connect)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(writer) if concurrent else None
        result = inbox.close_session()
        if future:
            future.result(timeout=10)
    with closing(independent._connect()) as db:
        assert db.execute("SELECT COUNT(*) FROM operations").fetchone()[0] == 0
    assert result["undo_history_entries_cleared"] == initial + concurrent, "cleared count omitted a committed operation"
    assert result["recycle_handoff_plan"] == [] and result["permanent_deletes"] == 0
