from concurrent.futures import ThreadPoolExecutor
import sqlite3
import threading

import pytest

from memorive.documents.inbox.store import InboxStore


@pytest.mark.parametrize("has_item,changes", [(False, True), (True, True), (False, False), (True, False)])
def test_change_page_records_and_high_water_mark_share_a_snapshot(tmp_path, monkeypatch, has_item, changes):
    store = InboxStore(tmp_path/"changes.sqlite")
    writer_store = InboxStore(store.database_path)
    def create(key):
        return writer_store.create_or_get_item({"item_id": key, "batch_id": "batch", "state": "QUEUED", "value": "original"})
    if has_item:
        create("first")
    before = store.changed_items(0, 5)
    page_read, committed = threading.Event(), threading.Event()
    class Connection(sqlite3.Connection):
        def execute(self, sql, *params):
            if changes and "MAX(sequence)" in sql and not page_read.is_set():
                page_read.set()
                assert committed.wait(10)
            return super().execute(sql, *params)
    def connect():
        db = sqlite3.connect(store.database_path, factory=Connection)
        db.row_factory = sqlite3.Row
        return db
    def writer():
        assert page_read.wait(10)
        try:
            if has_item:
                writer_store.update_item("first", "EDITED", lambda row: row.update(value="changed"))
            create("second")
        finally:
            committed.set()
    monkeypatch.setattr(store, "_connect", connect)
    with ThreadPoolExecutor(max_workers=1) as pool:
        fut = pool.submit(writer) if changes else None
        observed = store.changed_items(0, 5)
        if fut:
            fut.result(timeout=10)
    assert observed == before, "inbox change page spans multiple committed versions"
    following = store.changed_items(observed[2], 5)
    if changes:
        assert following[0] and following[0][-1] == following[2]
        assert [item["item_id"] for item in following[1]] == (["first", "second"] if has_item else ["second"])
    else:
        assert following == ([], [], before[2])
