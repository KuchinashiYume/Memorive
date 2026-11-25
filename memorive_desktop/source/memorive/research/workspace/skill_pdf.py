"""Memorive's PDF reading for the memo-research Skill's scripts/sources.py, so that an agent on a computer without
Python needs no PDF library either.

skill_runner.py imports this module before it runs a script; sources.py then finds it by its name. Run with another
Python, sources.py uses PyMuPDF.
"""
from memorive.platform.pdf import engine_version, open_pdf


def identity() -> dict:
    """What converted a PDF, for source.json."""
    return {"engine": "memorive", "version": "1", "pypdfium2": engine_version(), "settings": {"use_ocr": False}}


def pages(path) -> list[str]:
    """The Markdown of each page."""
    from memorive.documents.processing.engines.pdfium import read_markdown
    return read_markdown(path).markdown


def picture(path, page: int) -> bytes:
    """A page as PNG, one and a half times its size."""
    with open_pdf(path) as pdf:
        return pdf.png(page, scale=1.5)
