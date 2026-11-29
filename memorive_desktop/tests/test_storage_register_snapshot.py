"""A register observed while another owner commits consists entirely of one database version."""
import sqlite3
import threading

from memorive.platform.folders.storage import StorageLocations


def test_live_register_joins_products_to_locations_of_the_same_commit(tmp_path, monkeypatch):
    database = tmp_path / "storage.sqlite3"
    locations = StorageLocations(lambda: database)
    with locations.writing() as db:
        db.execute("INSERT INTO locations VALUES ('old', '', ?, 0)", (str(tmp_path / "old"),))
        db.execute("INSERT INTO products VALUES ('job', 'paper', 'old', 123)")
    read_locations = threading.Event()
    commit_attempt = threading.Event()
    read_complete = threading.Event()
    errors = []
    original_connect = sqlite3.connect

    class Reader(sqlite3.Connection):
        def execute(self, sql, *args):
            # register() has consumed the locations cursor before starting this SELECT.
            if sql.startswith("SELECT name, location FROM choices"):
                read_locations.set()
                assert commit_attempt.wait(5)
            return super().execute(sql, *args)

    def writer():
        try:
            assert read_locations.wait(5)
            with original_connect(database, timeout=0, isolation_level=None) as db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("UPDATE locations SET id='new' WHERE id='old'")
                db.execute("UPDATE products SET location='new' WHERE job_id='job'")
                try:
                    db.execute("COMMIT")
                except sqlite3.OperationalError as exc:
                    assert exc.sqlite_errorcode == sqlite3.SQLITE_BUSY
                    commit_attempt.set()
                    assert read_complete.wait(5)
                    db.execute("COMMIT")
                else:
                    commit_attempt.set()
        except BaseException as exc:
            errors.append(exc)
            commit_attempt.set()

    monkeypatch.setattr(sqlite3, "connect", lambda *args, **kw: original_connect(*args, factory=Reader, **kw))
    task = threading.Thread(target=writer)
    task.start()
    try:
        observed = locations.register()
    finally:
        read_complete.set()
        task.join(7)
    assert not task.is_alive() and not errors
    assert observed.products["job"][1] in observed.locations
    latest = StorageLocations(lambda: database).register()
    assert latest.products["job"][1] == "new" and set(latest.locations) == {"new"}
