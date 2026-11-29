"""A missing external PDF does not waive the review of this run's local products."""
from pathlib import Path
import pytest
from test_cli_requests_and_paper_review import paper


@pytest.mark.parametrize("keeper", ["zotero","obsidian"])
@pytest.mark.parametrize("changed", [False,True])
def test_missing_original_still_checks_the_card_and_analysis(paper, keeper, changed):
    review, document, children, originals = paper
    entry = review.library.core_entries_by_artifact_id[document]
    entry.update(source_held_by=keeper, source_file_exists=False)
    Path(entry["source_private_path"]).unlink()
    for child in children:
        review.open(child)
    assert review.confirm(document)["review"]["review_confirmed"]
    previous = review.path.read_bytes()
    path = Path(review.library.core_entries_by_artifact_id[children[1]]["private_path"])
    if changed:
        path.write_bytes(b"Changed synthetic analysis.")
    metadata = review.metadata(document)
    assert metadata["review_files_valid"] is (not changed)
    assert metadata["review_confirmed"] is (not changed)
    if changed:
        with pytest.raises(ValueError, match="HASH_MISMATCH"):
            review.confirm(document)
        assert review.path.read_bytes() == previous
        path.write_bytes(originals[path])
        assert review.metadata(document)["review_confirmed"]
    else:
        assert review.confirm(document)["status"] == "PASS"
