import pytest

from memorive.documents.inbox import InboxController
from memorive.documents.inbox.contracts import InboxError


@pytest.mark.parametrize("case", ["bad_trash", "missing_trash", "only_trash", "matching_copy", "only_bound", "no_local_copy"])
def test_restore_requires_the_bytes_in_the_undo_record(tmp_path, case):
    incoming = tmp_path/"input"
    incoming.mkdir()
    original = incoming/"paper.md"
    data = b"# Synthetic paper"
    original.write_bytes(data)
    inbox = InboxController(source_roots=[incoming], data_root=tmp_path/"inbox", include_sample_projection=False)
    item = inbox.import_paths([original], request_id="one")["items"][0]["item"]
    key = item["item_id"]
    bound = inbox.path_of(item["bound_locator"])
    if case == "no_local_copy":
        bound.chmod(0o600)
        bound.unlink()
    operation = inbox.soft_delete([key], operation_id="hide-paper")["operation"]
    locator = operation["items"][0]["trash_locator"]
    trash = inbox.path_of(locator) if locator else None
    if case in {"bad_trash", "missing_trash", "only_bound"}:
        trash.chmod(0o600)
        if case == "bad_trash":
            trash.write_bytes(b"another document")
        else:
            trash.unlink()
    if case in {"matching_copy", "only_bound"}:
        bound.write_bytes(data)
    events = inbox.store.events()
    if case in {"bad_trash", "missing_trash"}:
        try:
            inbox.undo()
        except InboxError as exc:
            assert exc.code == "INBOX_UNDO_BOUND_CONFLICT"
        else:
            pytest.fail("restored an item without its recorded bytes")
        assert inbox.store.read_item(key)["state"] == "TRASHED"
        assert inbox.store.read_operation("hide-paper") == operation
        assert inbox.store.events() == events and not bound.exists()
        if case == "bad_trash":
            assert trash.read_bytes() == b"another document"
        return
    assert inbox.undo()["restored_item_ids"] == [key]
    assert inbox.store.read_item(key)["state"] == "QUEUED"
    if case != "no_local_copy":
        assert bound.read_bytes() == data and not trash.exists()
    assert original.read_bytes() == data
