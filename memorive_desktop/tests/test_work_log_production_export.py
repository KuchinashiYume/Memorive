from pathlib import Path

import pytest

from memorive.desktop.work_log.product_controller import WorkLogProductController, WorkLogProductError


def make_controller(root, synthetic=False, tasks=None):
    desktop = Path(__file__).resolve().parents[1]
    return WorkLogProductController(None, None, desktop / "contracts" / "logging",
                                    desktop / "fixtures_logging", root,
                                    include_synthetic_projection=synthetic,
                                    core_job_provider=lambda: list(tasks or []))


@pytest.mark.parametrize("method", ["export_preview", "export_redacted_view"])
@pytest.mark.parametrize("with_task", [False, True])
def test_production_export_accepts_a_clean_projection(method, with_task, tmp_path):
    tasks = [{"job_id": "sample", "created_at": "2026-01-02T00:00:00Z", "control_state": "QUEUED"}] if with_task else []
    c = make_controller(tmp_path, tasks=tasks)
    p = {"time_range": "all"}
    if method == "export_redacted_view":
        p["export_id"] = "sample"
    result = c.call("work_log." + method, p)
    check = result.get("manifest", result)
    assert check["status"] == "PASS" and check["row_count"] == int(with_task)
    assert check["redacted_field_count"] == 0
    if method == "export_preview":
        assert not list(c.export_root.iterdir())
    else:
        assert c.call("work_log.verify_export", {"export_id": "sample"})["status"] == "PASS"


@pytest.mark.parametrize("mode", ["sample_ok", "sample_probe_missing", "production_detected"])
def test_export_audit_controls(mode, tmp_path):
    c = make_controller(tmp_path, synthetic=mode.startswith("sample"))
    if mode == "sample_ok":
        assert c.call("work_log.export_preview", {})["redacted_field_count"] >= 9
        return
    if mode == "sample_probe_missing":
        c._canaries = {"fields": [], "values": []}
        c._rows_by_id = {}
    else:
        c._canaries = {"fields": [], "values": ["WorkLogWorkLogPublicExport"]}
    with pytest.raises(WorkLogProductError, match="WORK_LOG_REDACTION_FAILED"):
        c.call("work_log.export_redacted_view", {"export_id": "sample"})
    assert not list(c.export_root.iterdir())
