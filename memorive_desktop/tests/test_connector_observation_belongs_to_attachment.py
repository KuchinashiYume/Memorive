from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from tests.test_connections import bring_in, workspace, vault


@pytest.mark.parametrize("replace", [True, False])
def test_completed_observation_only_updates_the_processing_it_polled(workspace, vault, replace):
    api = workspace.connections
    conn = api.save("default", "Notes", "folder", str(vault))
    bring_in(workspace, conn, "k12.md")
    [row] = workspace.store.list("connector_document", "default")
    polled = workspace.store.put("connector_document", row["id"], "default", dict(row, processing={"item_id": "first"}))
    ready, resume = Event(), Event()
    def poll():
        outcome = {"processing": {"item_id": "first", "control_state": "SUCCEEDED"},
                   "results": [{"id": "first-output", "markdown": "earlier", "title": "first"}]}
        ready.set()
        assert resume.wait(10)
        return api.observed(polled, outcome)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(poll)
        try:
            assert ready.wait(10)
            if replace:
                (vault / "k12.md").write_text("Replacement edition", encoding="utf-8")
                assert api.refresh(conn["id"])["changed"] == [row["id"]]
        finally:
            resume.set()
        assert future.result(timeout=10) is (not replace)
    current = api.document(conn, row["id"])
    if replace:
        assert not current["processing"]
        assert workspace.store.get("connector_result", row["id"]) is None
    else:
        assert current["processing"]["control_state"] == "SUCCEEDED"
        assert api.results_of(current)[0]["id"] == "first-output"
