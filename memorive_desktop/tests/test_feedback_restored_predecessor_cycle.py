"""Recovering a draft with a circular predecessor cannot hold the workspace transaction forever."""
import pytest

from tests.test_knowledge_drafts import registry_entries, review
from tests.test_knowledge_files import cited, data_root, propose, workspace


@pytest.mark.parametrize("single", [False, True])
def test_restored_revision_cycle_stops_before_registration(workspace, cited, monkeypatch, single):
    a = propose(workspace, cited)
    b = a if single else propose(workspace, cited, title="Next draft", predecessor=a["id"])
    with workspace.store.tx() as db:
        workspace.store.put("feedback", a["id"], "default", dict(a, predecessor=b["id"]), db=db)
    workspace.store.rebuild_from_files()
    a = workspace.store.get("feedback", a["id"])
    before = registry_entries(workspace)
    original = workspace.store.get
    reads = []
    def bounded_get(kind, identity, *args, **kwargs):
        if kind == "feedback":
            reads.append(identity)
            if len(reads) > 5:
                raise AssertionError("predecessor cycle revisited in a write transaction")
        return original(kind, identity, *args, **kwargs)
    monkeypatch.setattr(workspace.store, "get", bounded_get)
    with pytest.raises(ValueError, match="^FEEDBACK_REVISION_CYCLE$"):
        review(workspace, a)
    assert original("feedback", a["id"])["state"] == "review_pending"
    assert registry_entries(workspace) == before


def test_an_ordinary_predecessor_can_still_be_superseded(workspace, cited):
    first = propose(workspace, cited)
    second = propose(workspace, cited, title="New draft", predecessor=first["id"])
    assert review(workspace, second)["state"] == "active"
    assert workspace.store.get("feedback", first["id"])["state"] == "rejected"
