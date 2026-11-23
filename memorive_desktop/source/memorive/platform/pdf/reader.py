"""open_pdf and PdfReader, on PyMuPDF. The only module that imports a PDF library to read a file.

The library is loaded when a PDF is opened, so importing this module costs nothing and a missing library
shows as ImportError at that point. A damaged or empty file raises the library's own error (a
RuntimeError); reading text of a file that needs a password raises ValueError.
"""
from __future__ import annotations

from importlib.metadata import version
from pathlib import Path
from typing import NamedTuple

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
    return version("PyMuPDF")


def open_pdf(source: Path | str | bytes) -> PdfReader:
    """Open a PDF from a path or from its bytes. Close the reader, or use it in a with statement."""
    import pymupdf
    if isinstance(source, bytes):
        return PdfReader(pymupdf.open(stream=source, filetype="pdf"))
    return PdfReader(pymupdf.open(windows_io_path(source)))


class PdfReader:
    """An open PDF. Pages are counted from 1."""

    def __init__(self, document):
        self._document = document

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self) -> None:
        self._document.close()

    # ── the file ──

    @property
    def page_count(self) -> int:
        return len(self._document)

    @property
    def is_pdf(self) -> bool:
        """False for another kind of file the library could open, such as a picture named .pdf."""
        return bool(self._document.is_pdf)

    @property
    def locked(self) -> bool:
        """Whether it needs a password; its pages can be counted, not read."""
        return bool(self._document.needs_pass)

    def metadata(self) -> dict[str, str]:
        return self._document.metadata or {}

    def xmp(self) -> str:
        """The XMP metadata (XML text), empty if there is none."""
        return self._document.get_xml_metadata()

    # ── the text of a page ──

    def text(self, page: int) -> str:
        """The page's text, line by line."""
        return self._page(page).get_text()

    def text_sorted(self, page: int) -> str:
        """The same, from top to bottom and left to right."""
        return self._page(page).get_text("text", sort=True)

    def text_lines(self, page: int) -> list[tuple[int, list[str]]]:
        """The text blocks with their lines: (number, lines). Pictures take a number too, so the numbers
        are those of all blocks of the page."""
        blocks = self._page(page).get_text("dict")["blocks"]
        return [(number, ["".join(span["text"] for span in line["spans"]) for line in block["lines"]])
                for number, block in enumerate(blocks) if block.get("type") == 0]

    def text_blocks(self, page: int) -> list[tuple[int, tuple[float, float, float, float], str]]:
        """The text blocks from top to bottom: (number, box on the unrotated page, text)."""
        return [(block[5], tuple(block[:4]), block[4])
                for block in self._page(page).get_text("blocks", sort=True) if block[6] == 0]

    # ── the page itself ──

    def box(self, page: int) -> PageBox:
        found = self._page(page)
        return PageBox(tuple(found.rect), tuple(found.rect * found.derotation_matrix), found.rotation)

    def shown_box(self, page: int, box) -> list[float]:
        """Where a box of the unrotated page lies on the page as it is shown."""
        import pymupdf
        return list(pymupdf.Rect(box) * self._page(page).rotation_matrix)

    def has_pictures(self, page: int) -> bool:
        return bool(self._page(page).get_images())

    def png(self, page: int, *, dpi: int | None = None, scale: float = 1.0) -> bytes:
        """A picture of the page as it is shown, at so many dots per inch or so many times its size."""
        import pymupdf
        if dpi is not None:
            pixels = self._page(page).get_pixmap(dpi=dpi, alpha=False)
        else:
            pixels = self._page(page).get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
        return pixels.tobytes("png")

    def _page(self, page: int):
        return self._document.load_page(page - 1)
