"""A failed vector cleanup must leave the run ID reachable for repair."""
import pytest

from memorive.documents.processing import document_embed_embed as embed
from memorive.documents.processing.errors import VectorWriteVerifyError
from tests.modules.document_processing.test_vector_write_checks import _paper


@pytest.mark.parametrize("failure", ["add", "readback", "checkpoint"])
def test_failed_cleanup_identifies_the_rows_left_after_an_embedding_error(tmp_path, monkeypatch, failure):
    chunks, col, asked = _paper(tmp_path, monkeypatch, ["bge-m3"] * 3)
    diagnostics = []
    monkeypatch.setattr(embed, "log_error", lambda *args, **kwargs: diagnostics.append((args, kwargs)))
    if failure == "add":
        save = col.add
        def write_then_fail(**rows):
            save(**{k: values[:1] for k, values in rows.items()})
            raise OSError("write interrupted")
        monkeypatch.setattr(col, "add", write_then_fail)
    elif failure == "readback":
        col.short_read = True
    else:
        def fail_checkpoint(*args, **kwargs):
            raise OSError("checkpoint interrupted")
        monkeypatch.setattr(embed, "write_embedding_checkpoint", fail_checkpoint)
    cleanup = []
    def fail_delete(where):
        cleanup.append(where)
        raise PermissionError("store unavailable")
    monkeypatch.setattr(col, "delete", fail_delete)
    with pytest.raises(VectorWriteVerifyError) as caught:
        embed.embed(chunks)
    (run_id,) = {row["embedding_run_id"] for row in col.rows.values()}
    assert cleanup == [{"embedding_run_id": run_id}]
    assert len(col.rows) == (1 if failure == "add" else 3)
    assert asked == ["text 0", "text 1", "text 2"]
    assert run_id in str(caught.value) and "PermissionError" in str(caught.value)
    assert "已回滚" not in str(caught.value) and "零残留" not in str(caught.value)
    assert any(run_id in str(entry) and "PermissionError" in str(entry) for entry in diagnostics)
    assert not any("零残留" in str(entry) for entry in diagnostics)
    assert isinstance(caught.value.__cause__, PermissionError)
    assert isinstance(caught.value.__cause__.__context__, VectorWriteVerifyError if failure == "readback" else OSError)
