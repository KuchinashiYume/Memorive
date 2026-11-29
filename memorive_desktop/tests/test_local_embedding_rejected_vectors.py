"""A local vector batch is committed only after its matching execution evidence passes."""
import pytest
from tests.modules.model_gateway import test_local_seam as fixture
from memorive.models.gateway.local_embedding.seam import LocalEmbeddingSeam


@pytest.mark.parametrize("sample, reason", [
    ("__FAKE_EMBEDDING_TERMINAL_BINDING_MISMATCH__", "LOCAL_MODEL_TERMINAL_BINDING_MISMATCH"),
    ("__FAKE_EMBEDDING_WRONG_DIMENSION__", "LOCAL_EMBEDDING_VECTOR_DIMENSION_MISMATCH"),
    ("synthetic text", None),
])
def test_rejected_batch_exposes_no_vectors(tmp_path, sample, reason):
    work = tmp_path / "jobs"
    work.mkdir()
    seam = LocalEmbeddingSeam(fixture.CORE_SCHEMA, worker_script=fixture.FAKE_WORKER, clock=fixture.FIXED_CLOCK)
    outcome = seam.execute([sample], fixture.compatibility_manifest(tmp_path / "generation"),
                           workspace_parent=work, protected_roots=(fixture.REPO_ROOT,), job_id="batch",
                           attempt_id="attempt", data_ownership="self")
    assert outcome.error_code == reason and outcome.success is (reason is None)
    assert outcome.request_started and outcome.model_receipt is not None
    assert len(outcome.embeddings) == (1 if reason is None else 0)
    record = fixture.ChannelAttemptBuilder(fixture.CORE_SCHEMA, clock=fixture.FIXED_CLOCK).build(
        outcome.handoff, outcome.channel_binding)
    fixture.validate_channel_attempt(record)
    assert record["result_category"] == ("success" if reason is None else "error")
