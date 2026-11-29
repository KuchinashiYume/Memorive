"""open_pdf and PdfReader, on PDFium. The library is loaded when a PDF is opened, so a missing one shows
as ImportError there. A damaged or empty file raises PdfUnreadable (a RuntimeError). A file that
needs a password opens with locked set and no pages; reading from it raises ValueError.
"""
from __future__ import annotations

import io
import re
import zlib
from importlib.metadata import version
from pathlib import Path
from typing import NamedTuple

from memorive.platform.pdf.native import LOCK, REOPEN_AFTER, PdfUnreadable, open_document
from memorive.platform.windows_paths import windows_io_path


class PageBox(NamedTuple):
    """A page as it is shown, rotation applied: shown is (left, top, right, bottom) in points, from 0, 0.
    unrotated is the same for the page without its rotation; text positions are given in that one."""
    shown: tuple[float, float, float, float]
    unrotated: tuple[float, float, float, float]
    rotation: int

    @property
    def width(self) -> float:
        return self.shown[2] - self.shown[0]

    @property
    def height(self) -> float:
        return self.shown[3] - self.shown[1]


def engine_version() -> str:
    """The version of the PDF library, saved with what was read from a file."""
    return version("pypdfium2")


def open_pdf(source: Path | str | bytes) -> PdfReader:
    try:
        return PdfReader(source, open_document(source))
    except PdfUnreadable as error:
        if not error.locked:
            raise
        return PdfReader(source, None)


class PdfReader:
    """An open PDF. Pages are counted from 1."""

    def __init__(self, source, document):
        from memorive.platform.pdf.glyphs import Glyphs
        self._source, self._document = source, document
        self._glyphs = Glyphs()
        self._loaded = 0            # pages since the document was opened

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self) -> None:
        if self._document is not None:
            with LOCK:
                self._document.close()

    # ── the file ──

    @property
    def page_count(self) -> int:
        """0 for a locked file: PDFium does not show its pages."""
        if self._document is None:
            return 0
        with LOCK:
            return len(self._document)

    @property
    def locked(self) -> bool:
        return self._document is None

    def metadata(self) -> dict[str, str]:
        """title, author, subject, keywords, creator, producer, creationDate, modDate: those the file has."""
        if self._document is None:
            return {}
        with LOCK:
            found = self._document.get_metadata_dict(skip_empty=True)
        return {name[0].lower() + name[1:]: value for name, value in found.items()}

    def xmp(self) -> str:
        """The XMP metadata (XML text), empty if there is none or if the file is locked."""
        if self._document is None:
            return ""
        from pypdfium2 import raw
        with LOCK:
            if raw.FPDF_GetSecurityHandlerRevision(self._document) >= 0:
                # Encrypted, though it opens without a password: PDFium writes a copy in the clear.
                copy = io.BytesIO()
                self._document.save(copy, flags=raw.FPDF_REMOVE_SECURITY)
                return _xmp(copy.getvalue())
        return _xmp(self._source if isinstance(self._source, bytes) else windows_io_path(self._source).read_bytes())

    # ── the text of a page ──

    def text(self, page: int) -> str:
        return "".join(line + "\n" for _, lines in self._blocks(page) for line in lines)

    def text_lines(self, page: int) -> list[tuple[int, list[str]]]:
        """The text blocks with their lines: (number, lines). Pictures take a number too, so the numbers
        are those of all blocks of the page."""
        return [(block.number, lines) for block, lines in self._blocks(page)]

    def text_blocks(self, page: int) -> list[tuple[int, tuple[float, float, float, float], str]]:
        """The text blocks from top to bottom: (number, box on the unrotated page, text)."""
        found = [(block.number, block.box, "".join(line + "\n" for line in lines)) for block, lines in self._blocks(page)]
        return sorted(found, key=lambda row: (round(row[1][1], 1), row[1][0]))

    def _blocks(self, page):
        from memorive.platform.pdf.characters import read_page, text_blocks
        with LOCK:
            raw = self._page(page)
            try:
                read = read_page(raw, page, self._glyphs)
            finally:
                raw.close()
            self._glyphs.decide()
        return [(block, [line.plain for line in block.lines]) for block in text_blocks(read)]

    # ── the page itself ──

    def box(self, page: int) -> PageBox:
        with LOCK:
            raw = self._page(page)
            try:
                width, height = raw.get_size()
                rotation = raw.get_rotation()
            finally:
                raw.close()
        unrotated = (height, width) if rotation in (90, 270) else (width, height)
        return PageBox((0.0, 0.0, width, height), (0.0, 0.0, *unrotated), rotation)

    def shown_box(self, page: int, box) -> list[float]:
        """Where a box of the unrotated page lies on the page as it is shown."""
        found = self.box(page)
        width, height = found.unrotated[2:]
        left, top, right, bottom = box
        return {0: [left, top, right, bottom], 90: [height - bottom, left, height - top, right],
                180: [width - right, height - bottom, width - left, height - top],
                270: [top, width - right, bottom, width - left]}[found.rotation]

    def has_pictures(self, page: int) -> bool:
        from memorive.platform.pdf.characters import has_pictures
        with LOCK:
            raw = self._page(page)
            try:
                return has_pictures(raw)
            finally:
                raw.close()

    def png(self, page: int, *, dpi: int | None = None, scale: float = 1.0) -> bytes:
        """A picture of the page as it is shown, at so many dots per inch or so many times its size."""
        with LOCK:
            raw = self._page(page)
            try:
                bitmap = raw.render(scale=dpi / 72 if dpi is not None else scale)
                try:
                    picture = bitmap.to_pil().convert("RGB")
                finally:
                    bitmap.close()
            finally:
                raw.close()
        out = io.BytesIO()
        picture.save(out, format="PNG")
        return out.getvalue()

    def _page(self, page: int):
        """The page as PDFium gives it; close it. Needs LOCK."""
        if self._document is None:
            raise ValueError("PDF_PASSWORD_REQUIRED")
        if self._loaded == REOPEN_AFTER:
            self._document.close()
            self._document = open_document(self._source)
            self._glyphs.opened()
            self._loaded = 0
        self._loaded += 1
        return self._document[page - 1]


# ── XMP ──
# PDFium has no call for it. The catalog names the stream; the catalog lies in the file as it is, or in one of
# its object streams, deflated. Other XMP streams belong to pictures.

_STREAM = re.compile(rb"/Type\s*/ObjStm\b")


def _xmp(data: bytes) -> str:
    texts = [data] + [_stream(data, match.start()) for match in _STREAM.finditer(data)]
    for text in reversed(texts):            # an update adds its objects at the end
        for match in reversed(list(re.finditer(rb"/Type\s*/Catalog\b", text))):
            named = re.search(rb"/Metadata\s+(\d+)\s+(\d+)\s+R", _dictionary(text, match.start()))
            if named:
                objects = list(re.finditer(rb"(?<!\d)%s\s+%s\s+obj\s*<<" % named.groups(), data))
                return _stream(data, objects[-1].end()).decode("utf-8", "replace").strip("\x00 \r\n\t\ufeff") if objects else ""
    return ""


def _dictionary(text: bytes, inside: int) -> bytes:
    """The dictionary around a place in it."""
    depth = start = 0
    for match in reversed(list(re.finditer(rb"<<|>>", text[max(0, inside - 20000):inside]))):
        depth += 1 if match.group() == b">>" else -1
        if depth < 0:
            start = max(0, inside - 20000) + match.start()
            break
    depth = 0
    for match in re.finditer(rb"<<|>>", text[start:start + 60000]):
        depth += 1 if match.group() == b"<<" else -1
        if depth == 0:
            return text[start:start + match.end()]
    return text[start:start + 60000]


def _stream(data: bytes, inside: int) -> bytes:
    """The content of the stream in whose dictionary a place lies; empty if it cannot be read."""
    begin = re.compile(rb"stream\r?\n").search(data, inside)
    end = data.find(b"endstream", begin.end()) if begin else -1
    if end < 0:
        return b""
    raw = data[begin.end():end]
    if b"/FlateDecode" not in _dictionary(data, inside):
        return raw
    try:
        return zlib.decompressobj().decompress(raw)
    except zlib.error:          # encrypted or damaged
        return b""
