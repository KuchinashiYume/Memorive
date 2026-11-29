import json

import pytest

from tests.test_refinement_item_edits import _library


@pytest.mark.parametrize("axis, value", [("sort", "unsupported"), ("page", 0), ("page_size", 101),
                                         ("page", "text"), ("view", "unknown"), ("page", 2)])
def test_view_change_publishes_only_after_projection_succeeds(tmp_path, axis, value):
    library, _, _ = _library(tmp_path)
    before = library.state_path.read_bytes()
    metrics = library.call("library.effect_metrics", {})
    params = {"view": "memorive", axis: value}
    if (axis, value) == ("page", 2):
        result = library.call("library.set_view", params)
        assert result["revision"] == library.call("library.restore", {})["revision"]
        assert library.call("library.list_artifacts", {})["page"] == 2
    else:
        with pytest.raises(ValueError):
            library.call("library.set_view", params)
        assert library.state_path.read_bytes() == before
        assert library.call("library.list_artifacts", {})["page"] == 1
        assert library.call("library.effect_metrics", {})["local_projection_writes"] == metrics["local_projection_writes"]

def test_resetting_an_older_invalid_sort_recovers_the_saved_view(tmp_path):
    library, _, _ = _library(tmp_path)
    state = json.loads(library.state_path.read_text("utf-8"))
    state["sort"] = "older-invalid-value"
    library.state_path.write_text(json.dumps(state), encoding="utf-8")
    receipt = library.call("library.set_view", {"view": "literature", "sort": "name_asc"})
    recovered = library.call("library.list_artifacts", {})
    assert recovered["sort"] == "name_asc" and recovered["view_snapshot_id"] == receipt["view_snapshot_id"]
