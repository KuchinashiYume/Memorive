import pytest
from test_embedding_exam_pack_snapshots import synthetic_exam, plan


@pytest.mark.parametrize("indices", [(0, 1, 2), (-1, 1, 2), (1, 2, 5), (4, 2, 1), (1, 1, 1), (True, 2, 3)])
def test_diagnostic_sample_positions_are_one_based_and_local(tmp_path, indices):
    executor, _ = synthetic_exam(tmp_path, indices)
    try:
        result = plan(executor)
    except IndexError:
        pytest.fail("invalid diagnostic positions bypassed the plan refusal")
    if indices == (4, 2, 1):
        assert result["status"] == "READY"
        selected = executor._load_assets()["adversarial_forms"]["A"]["corpora"]
        assert [r["corpus_id"] for r in selected] == ["A-3", "A-1", "A-0"]
    else:
        assert result["status"] == "NOT_AVAILABLE", "invalid diagnostic positions bypassed the plan refusal"
        assert result["provider_calls"] == 0
