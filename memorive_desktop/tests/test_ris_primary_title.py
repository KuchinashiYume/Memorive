"""RIS primary titles from bibliography imports survive preview and reconnection."""
import pytest
from memorive.research.workspace.bibliography import parse


@pytest.mark.parametrize("fields, expected", [
    ("T1  - Primary title", "Primary title"),
    ("T1  - Multiple\n      title lines\nCT  - Caption", "Multiple\ntitle lines"),
    ("CT  - Older alternate", "Older alternate"),
    ("T1  - Alternate\nTI  - Preferred", "Preferred"),
    ("AU  - Example, A.", None),
])
def test_import_primary_title(tmp_path, fields, expected):
    path = tmp_path / "synthetic.ris"
    path.write_bytes(("TY  - JOUR\nID  - abc123\n" + fields + "\nER  - \n").replace("\n","\r\n").encode())
    if expected is None:
        with pytest.raises(ValueError, match="^BIBLIOGRAPHY_TITLE_MISSING$"):
            parse(path)
        return
    [row] = parse(path)
    assert row["title"] == expected and row["source_key"] == "abc123"
