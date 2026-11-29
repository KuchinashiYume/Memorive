from zipfile import ZipFile

import pytest

from memorive.documents.processing.document_conversion.adapters import _xlsx_adapter


@pytest.mark.parametrize(
    "index,expected",
    [
        ("²", "²"), ("①", "①"), ("9" * 5000, "9" * 5000), ("2", "2"),
        ("0", "shared"), ("０", "shared"), ("not-a-number", "not-a-number"),
    ],
    ids=["superscript", "circled", "too-long", "outside-range", "valid", "full-width", "text"],
)
def test_bad_shared_string_index_does_not_discard_the_whole_sheet(tmp_path, index, expected):
    path = tmp_path / "sheet.xlsx"
    with ZipFile(path, "w") as archive:
        archive.writestr("xl/sharedStrings.xml", "<sst><si><t>shared</t></si></sst>")
        archive.writestr(
            "xl/worksheets/sheet1.xml",
            "<worksheet><sheetData>"
            f'<c r="A1" t="s"><v>{index}</v></c><c r="B1"><v>37</v></c>'
            "</sheetData></worksheet>",
        )

    converted = _xlsx_adapter(path)

    assert f"A1={expected} | B1=37" in converted.text
    assert converted.anchor_kind == "sheet"
    assert converted.anchor_map[0]["ordinal"] == 1
