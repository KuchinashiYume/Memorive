"""Check table rows against labels recorded from rendered input pages before conversion."""
import hashlib
import json
import os
from pathlib import Path

import pytest


@pytest.mark.parametrize("layout", ["wrapped-label", "column-placeholders"])
def test_printed_labels_and_values_stay_in_their_cells(layout):
    from memorive.documents.processing.engines.pdfium import read_markdown

    root = Path(os.environ.get("MEMORIVE_TEST_DATA_DIR", ""))
    labels = root / "printed_table_rows.json"
    if not labels.is_file():
        pytest.skip("requires printed source rows and the corresponding PDFs")
    cases = [s for s in json.loads(labels.read_text(encoding="utf8"))["sources"] if s["layout"] == layout]
    if not cases:
        pytest.skip("no printed rows supplied for this layout")
    for case in cases:
        source = root / case["file"]
        assert hashlib.sha256(source.read_bytes()).hexdigest() == case["sha256"]
        page = read_markdown(source).markdown[case["page"] - 1]
        rows = [[cell.strip() for cell in line.strip().strip("|").split("|")]
                for line in page.splitlines() if line.startswith("|")]
        for wanted in case["rows"]:
            matches = [r for r in rows if r == wanted]
            assert len(matches) == 1, wanted
        assert [row for row in rows if row in case["rows"]] == case["rows"]
