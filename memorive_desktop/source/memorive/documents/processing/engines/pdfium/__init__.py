"""A PDF's pages as Markdown, with PDFium and our own layout code, for pdfium_engine.py. In order:
read_pages (platform/pdf/characters.py) gathers characters into words and lines; glyphs.py there
decides fonts without a usable text map; take_out (margins.py) drops running heads, page and line
numbers; the Writer (writing.py) finds tables (tables.py) and writes headings, paragraphs and
tables. Nothing is guessed from what the text says: an unnamed glyph is U+FFFD, and each page says
what may be wrong with it so the page OCR can take over.
"""
from __future__ import annotations

from dataclasses import dataclass

from memorive.documents.processing.engines.pdfium import margins
from memorive.platform.pdf.glyphs import Glyphs
from memorive.platform.pdf.characters import Page, read_pages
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
