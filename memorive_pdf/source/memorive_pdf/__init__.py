"""Memorive-PDF converts with PyMuPDF what Memorive cannot read by itself: PDFs in two families of old fonts, and PDFs
that PDFium cannot open. It is a program of its own (program.py beside this folder), under the licence in
memorive_pdf/LICENSE.

  conversion.py                a PDF becomes Markdown; calls the modules below
  legacy_*.py                  the recovery of text in old fonts
  chinese_text_coverage.py     text the layout left out; pages that need OCR
  tables/                      what the glyphs of the old fonts show (Memorive's tables)
  place.py                     tells Memorive where this program is

Memorive's side is memorive_desktop/source/memorive/documents/processing/engines/pdf_component.py. Neither imports
the other.
"""
VERSION = "2.00"     # Memorive's version
FORMAT = 1           # of the request and the answer; Memorive uses a program of its own format only
