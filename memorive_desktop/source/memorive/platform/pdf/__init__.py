"""Reading PDF files: the one way the app opens a PDF it only reads (open_pdf; pages count from 1).
Everything comes back as plain data and no object of the PDF library leaves this folder, so the
library can be changed here. Converting a PDF to Markdown starts from the same lines
(documents/processing/engines/pdfium). tests/test_pdf_reading.py keeps the list of modules that
import a PDF library.

native.py      opens a document with PDFium and holds the lock
characters.py  reads a page into words and lines
glyphs.py      the characters of fonts without a text map, with old_font_tables.py and
               old_type1_tables.py
"""
from memorive.platform.pdf.native import PdfUnreadable
from memorive.platform.pdf.reader import PageBox, PdfReader, engine_version, open_pdf

__all__ = ["PageBox", "PdfReader", "PdfUnreadable", "engine_version", "open_pdf"]
