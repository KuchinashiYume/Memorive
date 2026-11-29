"""A failed restore leaves the inbox free for a retry when the external file becomes available again."""
import pytest

from memorive.documents.storage import external
from test_originals_held_elsewhere_processing import Desk, PDF


def test_changed_external_bytes_never_become_the_bound_inbox_file(tmp_path, monkeypatch):
    desk = Desk(tmp_path)
    item_id = desk.add(desk.zotero, desk.held())
    desk.run()
    item = desk.inbox.store.read_item(item_id)
    bound = desk.copy_of(item_id)
    assert not bound.exists()
    original_where = external.where

    def replace_after_lookup(held):
        state, located = original_where(held)
        assert state == external.PRESENT
        located.write_bytes(PDF + b"changed after lookup")
        return state, located

    with monkeypatch.context() as patch:
        patch.setattr(external, "where", replace_after_lookup)
        with pytest.raises(ValueError, match="Core_BOUND_SOURCE_HASH_MISMATCH"):
            desk.worker.source_path(item)

    assert not bound.exists()
    desk.zotero.write_bytes(PDF)
    assert desk.worker.source_path(item).read_bytes() == PDF
