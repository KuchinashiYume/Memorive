"""Reading PDF files: the one way every part of the app opens a PDF it only reads.

    with open_pdf(source) as pdf:      # source: a path, or the file's bytes
        pdf.page_count
        pdf.text(1)                    # pages are counted from 1

The inbox counts pages, the discovery index reads metadata, research reads text and shows pages to the
vision model, document processing reads positions and makes page pictures for OCR, the window shows a
page with its blocks. Everything comes back as plain data (text, numbers, tuples, bytes); no object of the
PDF library leaves the reader, so the library can be changed in one place (reader.py). PdfReader says what
can be read.

Converting a PDF to Markdown is another matter: those engines are chosen in
memorive/documents/processing/engines/ and use the PDF library directly. A test (tests/test_pdf_reading.py)
keeps the list of modules that import it.
"""
from memorive.platform.pdf.reader import PageBox, PdfReader, engine_version, open_pdf

__all__ = ["PageBox", "PdfReader", "engine_version", "open_pdf"]
