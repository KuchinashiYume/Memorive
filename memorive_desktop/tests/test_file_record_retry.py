"""A retried workspace transaction must put all its records back on disk."""
import pytest

from memorive.research.workspace.file_kinds import data_files
from memorive.research.workspace.store import Store


@pytest.mark.parametrize(("kind", "initial", "body"), [
    ("research_metadata", {"text": "before"}, {"text": "kept"}),
    ("artifact", {"title": "before", "state": "pending"}, {"title": "kept", "state": "active"}),
    ("thread", {"title": "chat", "messages": []},
     {"title": "chat", "messages": [{"id": "message1", "role": "user", "text": "kept"}]}),
])
@pytest.mark.parametrize("already_saved", [False, True])
def test_retry_writes_each_rolled_back_record(tmp_path, monkeypatch, kind, initial, body, already_saved):
    root = tmp_path / "data" / "workspace" / "research_workspace"
    store = Store(root, files=data_files(root))
    identity = "one"
    if already_saved:
        store.put(kind, identity, "default", initial)

    def write_both():
        with store.tx() as db:
            store.put(kind, identity, "default", body, db=db)
            store.put("weight_policy", "policy1", "default", {"level": 2}, db=db)

    def disk_full(files, entry):
        raise OSError("disk full")

    with monkeypatch.context() as patch:
        patch.setattr(store.files.kinds["weight_policy"], "write", disk_full)
        with pytest.raises(OSError, match="disk full"):
            write_both()
    before = store.files.scan().entries
    if already_saved:
        assert before[kind, identity][0].body == initial
    else:
        assert (kind, identity) not in before
    assert store.get("weight_policy", "policy1") is None

    write_both()
    # Open the files independently, as for a rebuild on another computer.
    scan = data_files(root).scan()
    assert not scan.problems
    persisted = scan.entries[kind, identity][0]
    assert persisted.body == body
    assert persisted.revision == store.get(kind, identity)["revision"] == (2 if already_saved else 1)
    assert scan.entries["weight_policy", "policy1"][0].body == {"level": 2}
