"""A source can be replaced after its path and announced size were checked by the attachment window."""
from pathlib import Path

import pytest

from memorive.research.workspace import attachments
from test_attachments import attach, workspace


@pytest.mark.parametrize("initial,replacement,error", [(8, 75, "SOURCE_TOO_LARGE"), (8, 64, None),
                                                      (48, 8, None), (8, 0, "ATTACHMENT_EMPTY"),
                                                      (65, None, "SOURCE_TOO_LARGE")])
def test_size_of_attachment_actually_read(workspace, tmp_path, monkeypatch, initial, replacement, error):
    assert attachments.MAX_FILE_BYTES == 64 * 1024 * 1024
    monkeypatch.setattr(attachments, "MAX_FILE_BYTES", 64)
    thread = workspace.thread_create()
    src = tmp_path / "selected.txt"
    src.write_bytes(b"x" * initial)
    other = tmp_path / "next.txt"
    if replacement is not None:
        other.write_bytes(b"z" * replacement)
    opened = Path.open
    changes = []
    def open_after_selection(path, mode="r", *args, **kwargs):
        if mode == "rb" and path.name == src.name and replacement is not None and not changes:
            other.replace(src)
            changes.append(True)
        return opened(path, mode, *args, **kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", open_after_selection)
        result = attach(workspace, thread, src)
    [item] = result["items"]
    assert bool(changes) == (replacement is not None)
    assert item.get("error") == error, "the delivered attachment exceeded or missed its intake limit"
    if error is not None:
        assert result["status"] == "PARTIAL" and list(workspace.attachments.root.iterdir()) == []
        assert not workspace.store.get("thread", thread["id"]).get("artifact_ids")
    else:
        assert item["status"] == "READY" and result["status"] == "COMPLETE"
        record = workspace.store.get("artifact", item["id"])
        assert Path(record["path"]).read_bytes() == b"z" * replacement
