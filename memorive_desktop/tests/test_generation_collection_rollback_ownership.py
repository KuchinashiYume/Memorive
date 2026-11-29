import pytest

from memorive.documents.processing.vector_generation import GenerationError, IsolatedChromaGeneration
from tests.modules.document_processing import test_vector_generation as fixture


@pytest.mark.parametrize("mode", ["already_exists", "create_conflict", "after_rollback", "after_failed_build", "own_failed_build", "repeat_without_successor"])
def test_rollback_only_for_collection_this_build_acquired(tmp_path, mode):
    root = tmp_path/"generation"
    client = fixture.FakeClient()
    name = "local_retrieval_example"
    def create_other():
        collection = fixture.FakeCollection(name, {"revision": "independent"})
        collection.rows["sentinel"] = {"document": "synthetic later data"}
        client.collections[name] = collection
        return collection
    other = None
    if mode == "already_exists":
        other = create_other()
    elif mode == "create_conflict":
        def concurrent_creation(**kwargs):
            nonlocal other
            other = create_other()
            raise ValueError("collection exists")
        client.create_collection = concurrent_creation
    manager = IsolatedChromaGeneration(allowed_root=tmp_path, generation_root=root, protected_roots=(),
                                       client_factory=lambda **kwargs: client, clock=fixture.FIXED_CLOCK)
    args = dict(generation_id="example", parent_generation_id=None, compatibility_manifest=fixture.manifest(root),
                chunks=fixture.CHUNKS, vectors=fixture.VECTORS)
    if mode in {"already_exists", "create_conflict", "after_failed_build", "own_failed_build"}:
        with pytest.raises(GenerationError) as failure:
            manager.build(**args, fail_after_add=mode in {"own_failed_build", "after_failed_build"})
        if mode in {"already_exists", "create_conflict"}:
            assert client.collections.get(name) is other, "rollback deleted another collection"
            assert failure.value.receipt["collection_residual"] and failure.value.receipt["result"] == "RECOVERY_REQUIRED"
        else:
            assert not client.list_collections() and failure.value.receipt["result"] == "PASS"
    else:
        manager.build(**args)
        assert manager.rollback(reason="done")["collection_existed_before"]
    if mode in {"after_rollback", "after_failed_build"}:
        other = create_other()
        try:
            manager.rollback(reason="repeat")
        except GenerationError:
            pass
        assert client.collections.get(name) is other, "rollback deleted another collection"
    if other is not None:
        assert other.rows["sentinel"]["document"] == "synthetic later data"
    if mode == "repeat_without_successor":
        assert manager.rollback(reason="repeat")["collection_existed_before"] is False
