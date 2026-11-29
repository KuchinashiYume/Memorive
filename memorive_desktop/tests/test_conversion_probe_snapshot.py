"""A document probe describes one source snapshot, including ZIP part identity."""
import hashlib
import io
import os
from pathlib import Path
import zipfile

import pytest

from memorive.documents.processing.document_conversion import probe_document


def archive(part):
    target = io.BytesIO()
    with zipfile.ZipFile(target, "w") as package:
        package.writestr(part, "<fixture/>")
    return target.getvalue()


@pytest.mark.parametrize("suffix, first, second, detected", [
    (".txt", b"original text", b"%PDF-changed\n%%EOF", "txt"),
    (".docx", archive("word/document.xml"), archive("xl/workbook.xml"), "docx"),
])
def test_swap_after_first_read(tmp_path, monkeypatch, suffix, first, second, detected):
    path = tmp_path / ("input" + suffix)
    replacement = tmp_path / "replacement"
    path.write_bytes(first)
    replacement.write_bytes(second)
    original_open = Path.open
    reads = []
    class FirstRead:
        def __init__(self, handle):
            self.handle = handle
        def __enter__(self):
            return self.handle
        def __exit__(self, *args):
            self.handle.close()
            os.replace(replacement, path)
    def open_file(self, mode="r", *args, **kwargs):
        handle = original_open(self, mode, *args, **kwargs)
        if self == path and mode == "rb":
            reads.append(mode)
            if len(reads) == 1:
                return FirstRead(handle)
        return handle
    monkeypatch.setattr(Path, "open", open_file)
    result = probe_document(path)
    assert (result.status, result.detected_format) == ("match", detected)
    assert result.source_size == len(first)
    assert result.source_sha256 == hashlib.sha256(first).hexdigest().upper()
    assert reads == ["rb"] and path.read_bytes() == second


@pytest.mark.parametrize("suffix, limit, status", [(".txt", 5, "match"), (".txt", 4, "resource_limit"),
                                                 (".other", 4, "unsupported")])
def test_threshold_and_unknown_results_retain_full_hash(tmp_path, suffix, limit, status):
    source = tmp_path / ("input" + suffix)
    source.write_bytes(b"12345")
    result = probe_document(source, max_source_bytes=limit)
    assert (result.status, result.source_size, result.source_sha256) == (
        status, 5, hashlib.sha256(b"12345").hexdigest().upper())
