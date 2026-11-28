"""Memorive's PDF reading for the memo-research Skill's scripts/sources.py, so an agent without Python
needs no PDF library: skill_runner.py imports this first and sources.py finds it by name. With
another Python, sources.py uses PyMuPDF.
"""
from memorive.platform.pdf import engine_version, open_pdf


def identity() -> dict:
    return {"engine": "memorive", "version": "1", "pypdfium2": engine_version(), "settings": {"use_ocr": False}}


def pages(path) -> list[str]:
    from memorive.documents.processing.engines.pdfium import read_markdown
    return read_markdown(path).markdown


def picture(path, page: int) -> bytes:
    with open_pdf(path) as pdf:
        return pdf.png(page, scale=1.5)
