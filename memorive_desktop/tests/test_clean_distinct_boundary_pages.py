"""Running headers are counted using distinct pages, including on very short pages."""
import json

import pytest
import yaml

from memorive.documents.front_matter import split_front_matter
from memorive.documents.processing import document_chunk_chunk as chunking
from memorive.documents.processing import document_clean_clean as cleaning
from memorive.platform.naming import folder_name


@pytest.mark.parametrize("layout,expected,removed", [
    ([["A local observation.", "A local observation."]], 2, 0),
    ([["A local observation.", "A local observation."], ["Different."]], 2, 0),
    ([["A local observation.", "Middle.", "A local observation."], ["Different."], ["Third."]], 2, 0),
    ([["A local observation.", "An opening."], ["A local observation.", "Different."]], 0, 2),
    ([["A local observation.", "A local observation."], ["A local observation."]], 0, 3),
])
def test_boundary_occurrences_survive_until_they_recur_across_pages(tmp_path, monkeypatch, layout, expected, removed):
    folder = tmp_path / folder_name("PAPER", "Title")
    folder.mkdir()
    monkeypatch.setattr(cleaning, "library_root", lambda target: tmp_path)
    monkeypatch.setattr(chunking, "library_root", lambda target: tmp_path)
    raw = folder / "raw.md"
    initial = "---\npaper_id: PAPER\ntitle: Title\ndata_ownership: self\n---\n"
    for page, lines in enumerate(layout, 1):
        initial += f"<!-- memorive:page:{page} -->\n" + "\n\n".join(lines) + "\n\n"
    raw.write_text(initial, encoding="utf8")
    clean = cleaning.clean(raw)
    _, header, body = split_front_matter(clean.read_text("utf8"))
    rows = [json.loads(line) for line in chunking.chunk(clean).read_text("utf8").splitlines()]
    assert body.count("A local observation.") == expected
    assert sum(row["text"].count("A local observation.") for row in rows) == expected
    report = yaml.safe_load(header)["clean_report"]
    assert report["removed_counts"]["running_header_footer"] == removed
    assert report["page_markers"] == len(layout)
    assert raw.read_text("utf8") == initial
