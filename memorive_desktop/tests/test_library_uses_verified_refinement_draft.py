import json
from pathlib import Path

import pytest

from memorive.documents.library.product_controller import LibraryProductError
from tests.test_refinement_item_edits import _library


@pytest.mark.parametrize("pathway", ["review", "edit", "readable", "ordinary", "already_changed"])
def test_library_uses_the_same_draft_it_verified(tmp_path, monkeypatch, pathway):
    library, artifact_id, edit = _library(tmp_path)
    path = library.resolve_refinement_private_artifact(artifact_id)
    original = json.loads(path.read_text("utf-8"))
    later = dict(original, created_at="later edition")
    later["brief"] = dict(original["brief"], items=[])
    open_text = Path.read_text
    if pathway == "already_changed":
        path.write_text(json.dumps(later), encoding="utf-8")
        with pytest.raises(LibraryProductError, match="LIBRARY_REFINEMENT_PRIVATE_HASH_MISMATCH"):
            edit(0, {"text": "New wording"})
        return
    reads = []
    def read_then_swap(self, *args, **kwargs):
        contents = open_text(self, *args, **kwargs)
        if self == path:
            reads.append(1)
            if len(reads) == 1 and pathway != "ordinary":
                incoming = path.with_suffix(".other")
                incoming.write_text(json.dumps(later), encoding="utf-8")
                incoming.replace(path)
        return contents
    monkeypatch.setattr(Path, "read_text", read_then_swap)
    if pathway == "readable":
        result = library.resolve_refinement_readable_artifact(artifact_id)
        assert original["brief"]["items"][0]["text"] in result.read_text("utf-8")
    elif pathway == "edit":
        assert edit(0, {"text": "New wording"})["saved"]
    else:
        result = library.call("library.refinement_review", {"draft_id": original["draft_id"]})
        assert result["history"][0]["saved_at"] == original["created_at"]
    if pathway != "ordinary":
        assert len(reads) == 1
