"""An older post-commit inbox notification cannot change already-current identities."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Event

from memorive.documents.inbox.store import InboxStore
from memorive.research.discovery.work_index import WorkIndex


def test_delayed_inbox_listener_cannot_merge_two_current_papers(tmp_path):
    inbox = InboxStore(tmp_path / "inbox.sqlite3")
    root = tmp_path / "identities"
    index = WorkIndex(root)
    old_identity = {"title": "Earlier identification", "identifiers": {"doi": "10.1234/earlier"}}
    new_identity = {"title": "Corrected identification", "identifiers": {"doi": "10.1234/current"}}
    # The earlier DOI already belongs to an entirely different paper with a delivered result.
    other = dict(old_identity, candidate_id="other", primary_direction_id="lab")
    other_work = index.commit_batch("prior-run", [other])["recommendations"][0]["stable_work_id"]
    inbox.create_or_get_batch({"batch_id": "b", "request_id": "r", "request_sha256": "a" * 64})
    inbox.create_or_get_item({"item_id": "i", "batch_id": "b", "state": "QUEUED", "content_sha256": "b" * 64})
    oldest_ready = Event()
    release_oldest = Event()
    receipts = {}
    def listener(item):
        if item["version"] == 1:
            oldest_ready.set()
            assert release_oldest.wait(10)
        receipts[item["version"]] = index.synchronize_file(item, item["bibliographic_identity"])
    inbox.change_listener = listener
    def update(identity):
        return inbox.update_item("i", "IDENTITY_UPDATED", lambda row: row.update(bibliographic_identity=identity))
    def contents():
        with closing(index.connect()) as db:
            return {table: sorted(tuple(row) for row in db.execute("SELECT * FROM " + table))
                    for table in ("works", "aliases", "files", "delivered", "feedback_clusters", "batches")}
    with ThreadPoolExecutor(max_workers=1) as pool:
        earlier = pool.submit(update, old_identity)
        try:
            assert oldest_ready.wait(10)
            corrected = update(new_identity)
            before_old_arrives = contents()
        finally:
            release_oldest.set()
        earlier.result(timeout=10)
    assert set(receipts) == {1, 2}
    assert corrected["version"] == inbox.read_item("i")["version"] == 2
    assert receipts[1] == {"status": "STALE_OR_REPLAY_IGNORED", "work_id": receipts[2]["work_id"], "duplicate_item_id": None}
    assert contents() == before_old_arrives
    reopened = WorkIndex(root)
    assert reopened.lookup(old_identity)["work_ids"] == [other_work]
    assert reopened.lookup(new_identity)["work_ids"] == [receipts[2]["work_id"]]
    assert other_work != receipts[2]["work_id"]
    assert reopened.seed("10.1234/current")["title"] == new_identity["title"]
    assert reopened.lookup(old_identity)["files"] == []
    assert reopened.lookup(new_identity)["delivered"] == []


def test_equal_version_replay_cannot_create_an_orphan_identity(tmp_path):
    db = WorkIndex(tmp_path)
    item = {"item_id": "i", "content_sha256": None, "state": "QUEUED", "version": 4}
    current = db.synchronize_file(item, {"identifiers": {"doi": "10.1234/correct"}})
    stale = {"identifiers": {"doi": "10.1234/obsolete"}}
    result = db.synchronize_file(item, stale)
    assert result == {"status": "STALE_OR_REPLAY_IGNORED", "work_id": current["work_id"], "duplicate_item_id": None}
    assert db.lookup(stale)["work_ids"] == []
    assert db.coverage()["works"] == 1


def test_legacy_unversioned_binding_can_still_receive_metadata(tmp_path):
    db = WorkIndex(tmp_path)
    item = {"item_id": "i", "content_sha256": "a" * 64, "state": "QUEUED"}
    old = db.synchronize_file(item, {"title": "unknown", "identifiers": {}})
    new = db.synchronize_file(item, {"title": "found", "identifiers": {"doi": "10.1234/found"}})
    assert new["work_id"] == old["work_id"]
    assert new["status"] == "BOUND"
    assert db.seed("10.1234/found")["title"] == "found"
