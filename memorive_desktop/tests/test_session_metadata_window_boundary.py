"""Metadata readers keep complete records when the bounded head and tail cover the file."""
import json

import pytest

from memorive.sessions.controller.local_cli import LocalCliSessionsMixin


def test_complete_metadata_window_preserves_crossing_utf8_record(tmp_path):
    path = tmp_path / "synthetic.jsonl"
    rows = [{"seq":1}, {"seq":2, "title":"科学笔记"}, {"seq":3}]
    raw = b"".join((json.dumps(row,ensure_ascii=False)+"\n").encode() for row in rows)
    path.write_bytes(raw)
    split = raw.index("学".encode())+1
    for tail in (len(raw)-split,len(raw)-split+8):
        assert LocalCliSessionsMixin._jsonl_regions(path,head_bytes=split,tail_bytes=tail) == (rows,False)


@pytest.mark.parametrize("tail", [0,17])
def test_gap_does_not_combine_two_unrelated_fragments(tmp_path, tail):
    path = tmp_path / "synthetic.jsonl"
    first = b'{"a":1}\n'
    last = b'{"b":2}\n'
    path.write_bytes(first + b'{"padding":"' + b"x"*1024 + b'"}\n' + last)
    rows,truncated = LocalCliSessionsMixin._jsonl_regions(path,head_bytes=14,tail_bytes=tail)
    assert rows == ([{"a":1},{"b":2}] if tail else [{"a":1}])
    assert truncated is True


def test_list_title_across_real_metadata_window(tmp_path):
    path = tmp_path / "synthetic.jsonl"
    limit = 1048576
    filler = b'{"padding":"' + b"x"*(limit-32) + b'"}\n'
    title = {"type":"custom-title","customTitle":"Synthetic handoff title"}
    path.write_bytes(filler + (json.dumps(title)+"\n").encode())
    row = LocalCliSessionsMixin()._claude_metadata(path)
    assert row["title"] == title["customTitle"]
    assert row["source_record_path"] == str(path.resolve())
