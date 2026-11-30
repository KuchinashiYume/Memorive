"""Check a converted table against labelled columns and rows read from the physical source."""
import hashlib
import json
import os
from pathlib import Path
import re

import pytest


def check_printed_table(markdown, spec):
    blocks = re.findall(r"(?:^\|[^\n]*\|[ \t]*(?:\n|$)){3,}", markdown, re.MULTILINE)
    for block in blocks:
        rows = [[c.strip() for c in line.strip().strip("|").split("|")] for line in block.splitlines()]
        if not all(any(cell.startswith(label) for cell in rows[0]) for label in spec["columns"]):
            continue
        header, _, *body = rows
        assert len(body) == spec["row_count"] + 1
        total = body[-1]
        assert total[0] == spec["total_label"]
        for label, expected in spec["columns"].items():
            k, = [k for k, cell in enumerate(header) if cell.startswith(label)]
            assert all(len(row) == len(header) for row in body)
            assert total[k] == expected["total"]
            if "values" in expected:
                values = [int(re.match(r"[\d,]+", row[k]).group().replace(",", "")) for row in body[:-1]]
                assert values == expected["values"]
        assert any(row[0] == spec["wrapped_label"] for row in body)
        return
    pytest.fail("the source column labels and total row must belong to one Markdown table")


def test_table_notes_and_values_remain_in_their_printed_columns():
    from memorive.documents.processing.engines.pdfium import read_markdown

    location = os.environ.get("MEMORIVE_TEST_DATA_DIR")
    if not location or not (Path(location) / "table_cells.json").is_file():
        pytest.skip("requires a supplied PDF with independently labelled table cells")
    root = Path(location)
    spec = json.loads((root / "table_cells.json").read_text(encoding="utf-8"))
    source = root / spec["file"]
    assert hashlib.sha256(source.read_bytes()).hexdigest() == spec["sha256"]
    check_printed_table(read_markdown(source).markdown[spec["page"] - 1], spec)
