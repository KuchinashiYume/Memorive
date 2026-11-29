from copy import deepcopy

import pytest

from memorive.exams.analysis import QualityAnalysisExamExecutor, _RepairForm
from memorive.exams.evaluation import analysis_exam


@pytest.mark.parametrize("mode", ["missing", "duplicate", "all_missing", "order", "subset_invalid", "unchanged", "wrong_retry"])
def test_repaired_rows_follow_requested_cases(tmp_path, monkeypatch, mode):
    executor = object.__new__(QualityAnalysisExamExecutor)
    ids = ["synthetic-A", "synthetic-B", "synthetic-C"]
    artifacts = ("claim_map", "analysis_summary")
    row_schema = {"type": "array", "items": {"type": "object", "required": ["case_id"],
                                              "properties": {"case_id": {"type": "string"}}}}
    schema = {"type": "object", "properties": {"form_A": {"type": "object",
              "properties": {name: deepcopy(row_schema) for name in artifacts}}}}
    state = {"analysis_anchor_normalizations": [], "analysis_semantic_repair_structural_retries": 0}
    form = _RepairForm("A", {key: {"source_case": {"case_id": key, "evidence_units": []}} for key in ids},
                       {}, {}, schema, 1, analysis_exam, "synthetic", tmp_path, state, {"kind": "API"}, None)
    def rows(keys, version):
        return {name: [dict({"case_id": key, "answer": version},
                            **({field: [] for field in analysis_exam.ANCHOR_ROLE_FIELDS} if name == "claim_map" else {}))
                       for key in keys] for name in artifacts}
    original = rows(ids, "first")
    if mode in ("missing", "wrong_retry"):
        del original["analysis_summary"][1]
    elif mode == "duplicate":
        original["analysis_summary"].append({**original["analysis_summary"][1], "answer": "second"})
    elif mode == "all_missing":
        original["claim_map"] = []
    elif mode == "order":
        original["analysis_summary"].reverse()
    elif mode == "subset_invalid":
        del original["claim_map"][1]["supporting_anchors"]
    calls = []
    def respond(**kwargs):
        request = kwargs["request"]
        calls.append(request)
        if len(calls) == 1:
            return {"form_A": deepcopy(original)}
        keys = request["residual_exact_set"]["A"]
        return {"form_A": rows([] if mode == "wrong_retry" else keys, "repaired")}
    monkeypatch.setattr(executor, "_stable_provider_call", respond)
    if mode == "wrong_retry":
        with pytest.raises(ValueError, match="ANALYSIS_REPAIR_SHARD_STRUCTURAL_EXACT_SET_MISMATCH"):
            executor._analysis_repair_chunk(form, ids, 1, 1)
        assert len(calls) == 2
        return
    result, receipt = executor._analysis_repair_chunk(form, ids, 1, 1)
    selected = [] if mode == "unchanged" else ids if mode in ("order", "all_missing") else [ids[1]]
    expected = rows(ids, "first")
    for name in artifacts:
        for item in expected[name]:
            if item["case_id"] in selected:
                item["answer"] = "repaired"
    assert result == expected
    assert len(calls) == 1 + bool(selected)
    assert receipt["structural_retry_used"] == state["analysis_semantic_repair_structural_retries"] == bool(selected)
    assert all(item["status"] == "PASS" for item in receipt["artifact_audits"].values())
