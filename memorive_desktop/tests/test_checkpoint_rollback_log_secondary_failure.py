import pytest

from memorive.documents.processing import document_embed_embed as embed
from memorive.documents.processing.errors import VectorWriteVerifyError
from tests.modules.document_processing.test_vector_write_checks import _paper


def test_failed_log_preserves_rollback_error_and_the_observed_run(tmp_path, monkeypatch):
    chunks, collection, asked = _paper(tmp_path, monkeypatch, ["bge-m3"] * 3)
    checkpoint = PermissionError("synthetic checkpoint")
    deletion = RuntimeError("synthetic cleanup")

    def fail_checkpoint(*args, **kwargs):
        raise checkpoint

    def fail_delete(*args, **kwargs):
        raise deletion

    def fail_log(*args, **kwargs):
        raise OSError("synthetic log unavailable")

    monkeypatch.setattr(embed, "write_embedding_checkpoint", fail_checkpoint)
    monkeypatch.setattr(collection, "delete", fail_delete)
    monkeypatch.setattr(embed, "log_error", fail_log)
    with pytest.raises(VectorWriteVerifyError) as caught:
        embed.embed(chunks)

    assert caught.value.__cause__ is deletion
    assert deletion.__context__ is checkpoint
    assert len(collection.rows) == 3
    assert asked == ["text 0", "text 1", "text 2"]
    assert next(iter(collection.rows.values()))["embedding_run_id"] in str(caught.value)
