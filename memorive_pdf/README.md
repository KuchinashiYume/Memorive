# Memorive-PDF

A program of its own that Memorive can use for PDFs it cannot read by itself: papers in two families of old fonts, and
files that PDFium cannot open. It converts them with [PyMuPDF](https://pymupdf.readthedocs.io/) and, like PyMuPDF, is
licensed under the GNU AGPL 3.0 ([LICENSE](LICENSE)). Memorive works without it.

## Using it

Unpack it anywhere and open `Memorive-PDF.exe` once. It tells Memorive where it is, in
`%LOCALAPPDATA%\Memorive-PDF\program.json`; from then on Memorive starts it when it needs it. After moving the folder,
open the program again. To stop using it, delete the folder.

A paper that Memorive-PDF converted says so in the report of its conversion.

`Memorive-PDF-<version>-source.zip`, beside the program on the release page, has the source of this program and of
PyMuPDF, PyMuPDF4LLM, PyMuPDF-Layout and MuPDF; `licenses` beside the program has the licences of what it is built from.

## From source

Python 3.13 with `pymupdf4llm==1.28.2` (it brings PyMuPDF, PyMuPDF-Layout and what they need), in an environment of its
own:

```text
python source/program.py                              tells Memorive to use this checkout
python source/program.py convert REQUEST RESPONSE     converts a PDF; source/program.py describes the two files
python -m pytest tests                                the tests
python build_component.py ...                         the files of a release; build_component.py says how
```

The tables of old fonts are Memorive's (`memorive_desktop/source/memorive/platform/pdf`), under the MIT License
(Copyright (c) 2026 KuchinashiYume); `source/memorive_pdf/tables` says how they get here. Memorive's side is
`memorive_desktop/source/memorive/documents/processing/engines/pdf_component.py`.
