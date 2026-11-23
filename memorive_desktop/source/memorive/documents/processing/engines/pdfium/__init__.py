"""A PDF's pages as Markdown, with PDFium (pypdfium2) and our own layout code. pdfium_engine.py calls it.

From top to bottom: read_pages (reading.py) gathers the characters of every page into words and lines;
glyphs.py decides what the characters of fonts without a usable text map are; take_out (margins.py) drops
running heads, page numbers and line numbers; the Writer (writing.py) finds the tables (tables.py) and writes
headings, paragraphs and tables. Nothing is guessed from what a text says: a glyph nobody can name becomes
U+FFFD, and each page says what may be wrong with it (Page), so that the page OCR can take over.
"""
from __future__ import annotations

from dataclasses import dataclass

from memorive.documents.processing.engines.pdfium import margins
from memorive.documents.processing.engines.pdfium.glyphs import Glyphs
from memorive.documents.processing.engines.pdfium.reading import Page, read_pages
from memorive.documents.processing.engines.pdfium.writing import Writer


@dataclass
class PdfMarkdown:
    markdown: list[str]          # one text per page
    pages: list[Page]
    glyphs: Glyphs
    line_numbers: bool           # a manuscript's line numbers were taken out


def read_markdown(path) -> PdfMarkdown:
    pages, glyphs = read_pages(path)
    line_numbers = margins.take_out(pages)
    writer = Writer(pages)
    markdown = [writer.page(page, scripts=page.hidden * 2 <= page.chars) for page in pages]
    return PdfMarkdown(markdown, pages, glyphs, line_numbers)
