"""Reading PDF files: the one way every part of the app opens a PDF it only reads.

    with open_pdf(source) as pdf:      # source: a path, or the file's bytes
        pdf.page_count
        pdf.text(1)                    # pages are counted from 1

The inbox counts pages, the discovery index reads metadata, research reads text and shows pages to the
vision model, document processing reads positions and makes page pictures for OCR, the window shows a
page with its blocks. Everything comes back as plain data (text, numbers, tuples, bytes); no object of the
PDF library leaves the reader, so the library can be changed in this folder. PdfReader says what can be read.

Below it: native.py opens a document with PDFium and keeps the lock; characters.py reads a page into words and
lines; glyphs.py says what the characters of fonts without a text map are, with the tables of old_font_tables.py
and old_type1_tables.py. Converting a PDF to Markdown starts from the same lines
(memorive/documents/processing/engines/pdfium); a test (tests/test_pdf_reading.py) keeps the list of modules that
import a PDF library.
"""
from memorive.platform.pdf.native import PdfUnreadable
from memorive.platform.pdf.reader import PageBox, PdfReader, engine_version, open_pdf

__all__ = ["PageBox", "PdfReader", "PdfUnreadable", "engine_version", "open_pdf"]
