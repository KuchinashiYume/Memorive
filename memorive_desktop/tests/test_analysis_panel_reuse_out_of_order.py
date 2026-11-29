from time import monotonic

import pytest

from memorive.exams.analysis import QualityAnalysisExamExecutor, _AnalysisExamRun
from memorive.exams.common import _file_sha256, _load_json, _sha256, _write_json_create_only


@pytest.mark.parametrize("order", [(3, 2, 1), (1, 3, 2), (1, 2, 3)])
def test_reuse_completed_result_from_panel_that_published_it(tmp_path, order):
    exam = QualityAnalysisExamExecutor(scratch_root=tmp_path, quality_package="memorive.exams.evaluation",
                                       reference_pack_root=tmp_path/"pack", pricing_profile_path=tmp_path/"prices")
    target = {"kind": "API", "model_name": "synthetic", "config_id": "test"}
    basis = exam._panel_cohort_basis("A"*64)
    root = tmp_path/"workflow_exams"
    comparison = "B"*64
    binding = "C"*64
    for index, slot in enumerate(order):
        # Explicit selection is an existing execution path, including a nonascending order.
        selection = exam._runtime_panel_selection(context={"workflow_exam_sample_slot": slot},
                                                  target=target, cohort_basis=basis)
        assert selection["sample_slot"] == slot and selection["existing_panel_count"] == index
        panel_id = f"workflow-exam-synthetic-{slot}"
        panel = root/panel_id
        record = {"schema_version": "DesktopAnalysisPrimaryPanelRecord-v1", "panel_id": panel_id,
                  "sample_slot": slot, "cohort_basis": basis, "model_identity": exam._panel_model_identity(target),
                  "single_panel_cache_eligible": False}
        record["panel_record_sha256"] = _sha256(record)
        _write_json_create_only(panel/"panel_scores"/"panel_record.json", record)
        public = {"stable_score_cache_eligible": index == 2, "comparison_binding_sha256": comparison,
                  "cohort_binding_sha256": binding if index == 2 else None, "score": 91}
        if index == 2:
            cohort = {"stable_score_cache_eligible": True, "comparison_binding_sha256": comparison,
                      "cohort_binding_sha256": binding, "status": "PASS"}
            cohort["cohort_result_sha256"] = _sha256(cohort)
            _write_json_create_only(panel/"panel_scores"/"cohort_result.json", cohort)
        _write_json_create_only(panel/"exam_result.json", public)
    assert exam._runtime_panel_selection(context={}, target=target, cohort_basis=basis)["cohort_already_complete"]
    plan = {"reference_pack_sha256": "A"*64, "panel_cohort_slots": [1, 2, 3], "comparison_binding_sha256": comparison,
            "plan_sha256": "D"*64, "profile_kind": "API", "mode": "synthetic"}
    new_root = root/"workflow-exam-reuse"
    run = _AnalysisExamRun(target, {}, lambda **kw: pytest.fail("unexpected model call"), plan, "synthetic",
                           monotonic(), new_root.name, new_root, {})
    try:
        result = exam._reuse_completed_cohort(run)
    except FileNotFoundError as exc:
        pytest.fail(f"completed cohort publisher overlooked: {exc.filename}")
    assert result["status"] == "PASS" and result["score"] == 91
    assert result["provider_calls"] == result["external_model_calls"] == 0
    assert result["reused_from_run_id"] == panel.name
    receipt = _load_json(new_root/"score_cache_reuse_receipt.json")
    assert receipt["source_exam_result_sha256"] == _file_sha256(panel/"exam_result.json")
    assert receipt["source_cohort_result_sha256"] == _file_sha256(panel/"panel_scores"/"cohort_result.json")
