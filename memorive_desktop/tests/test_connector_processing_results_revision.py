import pytest

from tests.test_connections import bring_in, workspace, vault


@pytest.mark.parametrize("replace", [False, True])
def test_new_attachment_processing_cannot_export_the_previous_file_results(workspace, vault, replace):
    api = workspace.connections
    connection = api.save("default", "Notes", "folder", str(vault))
    bring_in(workspace, connection, "k12.md")
    [doc] = workspace.store.list("connector_document", "default")
    action_id = []
    def submit(_document, request_id):
        action_id.append(request_id)
        return {"item_id": str(len(action_id))}
    api.processing_submit = submit
    def process():
        action = api.queue(connection["id"], "process", source_id=doc["id"])
        api.pump()
        assert workspace.store.get("connector_action", action["id"])["status"] == "DISPATCHED"
        return api.document(connection, doc["id"])
    first = process()
    api.observed(first, {"processing": first["processing"], "results": [
        {"id": "old-analysis", "title": "Earlier analysis", "markdown": "Only true for the earlier attachment."},
    ]})
    if replace:
        (vault / "k12.md").write_text("Second file edition with revised results.", encoding="utf-8")
        assert api.refresh(connection["id"])["changed"] == [doc["id"]]
        process()
    values = api.outputs(connection["id"], doc["id"])["items"]
    assert ("old-analysis" in {item["id"] for item in values}) is (not replace)
