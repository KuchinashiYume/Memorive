"""An extraction destination can be another directory entry for the operational log."""
import os

import pytest

from memorive.platform.logs import extract_module_logs


def test_extract_refuses_a_hard_link_to_the_source_and_preserves_all_records(tmp_path):
    source = tmp_path / "log.txt"
    original = b'{"module":"first"}\r\n{"module":"second"}\r\n'
    source.write_bytes(original)
    alias = tmp_path / "prior-export.txt"
    os.link(source, alias)
    assert source.samefile(alias)
    with pytest.raises(ValueError) as caught:
        extract_module_logs("first", log_path=source, out_path=alias)
    with pytest.raises(ValueError) as identical:
        extract_module_logs("first", log_path=source, out_path=source)
    assert str(caught.value) == str(identical.value)
    assert source.read_bytes() == original == alias.read_bytes()


def test_existing_distinct_destination_is_replaced_as_usual(tmp_path):
    source, dest = tmp_path / "log.txt", tmp_path / "previous.txt"
    source.write_text('{"module":"first"}\n{"module":"second"}\n', encoding="utf-8")
    dest.write_bytes(b"old extract")
    assert extract_module_logs("first", log_path=source, out_path=dest) == ['{"module":"first"}']
    assert dest.read_text("utf-8") == '{"module":"first"}\n'
