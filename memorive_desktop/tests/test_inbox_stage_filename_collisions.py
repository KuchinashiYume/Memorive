"""A multipart inbox selection keeps each chosen file and the digest that describes it."""
import hashlib
from pathlib import Path

import pytest

from memorive.desktop.api.inbox_files import InboxFilesMixin


@pytest.mark.parametrize("names", [
    ["note.txt", "note_3.txt", "note.txt"],
    ["NOTE.TXT", "note_4.TXT", "note_5.txt", "note.txt"],
    ["topic.md", "topic.md"],
    ["left.md", "right.md"],
])
def test_receipt_resolves_to_each_selected_file_in_order(tmp_path, names):
    api = InboxFilesMixin()
    api._inbox_source_root = tmp_path / "staged"
    api._inbox_source_root.mkdir()
    sources = []
    payloads = []
    for index, name in enumerate(names):
        folder = tmp_path / str(index)
        folder.mkdir()
        source = folder / name
        data = f"selected {index}: {name}".encode()
        source.write_bytes(data)
        sources.append(source)
        payloads.append(data)

    receipt = api.stage_inbox_paths([str(path) for path in sources])
    staged = [Path(path) for path in receipt["paths"]]
    assert len({str(p).casefold() for p in staged}) == len(names) == receipt["path_count"]
    assert [p.read_bytes() for p in staged] == payloads == [p.read_bytes() for p in sources]
    assert receipt["sha256s"] == [hashlib.sha256(data).hexdigest().upper() for data in payloads]
    assert receipt["original_names_preserved"] == all(p.name == s.name for p, s in zip(staged, sources))
    assert staged[0].name == sources[0].name
