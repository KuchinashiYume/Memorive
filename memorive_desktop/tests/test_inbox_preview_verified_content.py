"""A preview describes the contents actually displayed when a controlled copy changes."""
import base64
import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from memorive.desktop.api.inbox_files import InboxFilesMixin


@pytest.mark.parametrize("extension", [".txt", ".json", ".pdf", ".png"])
@pytest.mark.parametrize("replace", [True, False])
def test_preview_does_not_pair_earlier_digest_with_later_contents(tmp_path, monkeypatch, extension, replace):
    api = InboxFilesMixin()
    api._inbox_root = tmp_path
    target = tmp_path / ("item" + extension)
    original = b"first synthetic version"
    different = b"second synthetic version"
    target.write_bytes(original)
    signature = hashlib.sha256(original).hexdigest().upper()
    detail = {"item_id": "item", "bound_locator": target.name, "content_sha256": signature, "extension": extension}
    def lookup(method, params):
        assert (method, params) == ("inbox.item_detail", {"item_id": "item"})
        return detail
    api._service = SimpleNamespace(call=lookup)
    original_read = Path.read_bytes
    reads = []

    def replace_between_reads(path):
        raw = original_read(path)
        if path.name == target.name and not reads:
            reads.append(True)
            if replace:
                replacement = tmp_path / "replacement"
                replacement.write_bytes(different)
                replacement.replace(target)
        return raw

    monkeypatch.setattr(Path, "read_bytes", replace_between_reads)
    try:
        preview = api.get_inbox_preview("item")
    except ValueError as exc:
        assert replace and str(exc) == "INBOX_ITEM_HASH_MISMATCH"
    else:
        displayed = preview["text"].encode() if "text" in preview else base64.b64decode(preview["data_base64"])
        assert preview["content_sha256"] == signature == hashlib.sha256(displayed).hexdigest().upper()
    assert reads
