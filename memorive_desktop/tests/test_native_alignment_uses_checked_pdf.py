"""Native section evidence must come from the PDF bytes named in its receipt."""
import hashlib

import pytest

from memorive.documents.processing import native_section_alignment as alignment
from tests.test_pdf_reading import make, words


def test_pdf_replaced_after_hashing_cannot_supply_another_papers_native_text(tmp_path, monkeypatch, record_property):
    source = make(tmp_path / "[PDF] original.pdf", words("Original sample result is 24."))
    replacement = make(tmp_path / "replacement.pdf", words("Replacement sample result is 89."))
    original_sha = hashlib.sha256(source.read_bytes()).hexdigest().upper()
    native_open = alignment.open_pdf
    calls = []
    def swap_and_open(argument):
        replacement.replace(source)
        calls.append(1)
        return native_open(argument)
    monkeypatch.setattr(alignment, "open_pdf", swap_and_open)
    index, receipt = alignment.build_native_section_index(tmp_path, original_sha)
    record_property("native_text", index[1][2])
    assert calls == [1] and receipt["source_sha256"] == original_sha
    assert index[1][2] == "originalsampleresultis24"
    assert hashlib.sha256(source.read_bytes()).hexdigest().upper() != original_sha
    with pytest.raises(ValueError, match="CHINESE_SECTION_SOURCE_HASH_MISMATCH"):
        alignment.build_native_section_index(tmp_path, original_sha)
    assert calls == [1]
