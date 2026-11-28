"""PDFium itself (pypdfium2), loaded when the first PDF is opened. It is not made for threads: LOCK is
held for one operation (open, read a page, render, close) and never while a caller works with the
result, so a page picture waiting for a model does not hold up other files.
"""
from __future__ import annotations

import threading
from pathlib import Path

from memorive.platform.windows_paths import windows_io_path

LOCK = threading.RLock()
REOPEN_AFTER = 8       # pages; PDFium frees the pictures of scanned pages only with the document
_PASSWORD_ERROR = 4


class PdfUnreadable(RuntimeError):
    """PDFium cannot open the file. locked: it needs a password."""

    def __init__(self, message: str, locked: bool = False):
        super().__init__(message)
        self.locked = locked


def open_document(source: Path | str | bytes):
    """The open document of a path, or of a file's bytes. Use and close it under LOCK."""
    import pypdfium2
    with LOCK:
        try:
            return pypdfium2.PdfDocument(source if isinstance(source, bytes) else windows_io_path(source))
        except pypdfium2.PdfiumError as error:
            raise PdfUnreadable(str(error), locked=error.err_code == _PASSWORD_ERROR) from error
