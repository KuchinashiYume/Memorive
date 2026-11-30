"""Open the source documents supplied for a real-file run."""
from __future__ import annotations

import os
from pathlib import Path

import pytest


def test_source_pdfs_have_readable_pages():
    configured = os.environ.get("MEMORIVE_TEST_DATA_DIR", "").strip()
    if not configured:
        pytest.skip("MEMORIVE_TEST_DATA_DIR is not set")
    root = Path(configured)
    assert root.is_dir(), "configured test data directory is missing"
    import pypdfium2 as pdfium

    paper_folder = root / "papers" if (root / "papers").is_dir() else root
    papers = [path for path in paper_folder.iterdir() if path.suffix.casefold() == ".pdf"]
    assert papers, "test data contains no PDF originals"
    for paper in papers:
        with pdfium.PdfDocument(str(paper)) as doc:
            assert len(doc) > 0, paper.name
            page = doc[0]
            try:
                width, height = page.get_size()
                assert width > 0 and height > 0
            finally:
                page.close()
