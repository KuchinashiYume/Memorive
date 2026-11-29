"""A damaged record in an operational log must not hide later cost and diagnostic entries."""
import json

import pytest

from memorive.platform.logs import extract_module_logs
from memorive.research.analysis.cost_query import cost_summary


@pytest.mark.parametrize("damaged", [b"null", b"[]", b"42", b'"old text"', b'{"module":"MODEL_GATEWAY","bad":"\xff"}'])
@pytest.mark.parametrize("ending", [b"\r\n", b"\n", b"\r"])
def test_cost_and_diagnostic_extraction_resume_at_the_next_record(tmp_path, damaged, ending):
    source, selected = tmp_path / "log.txt", tmp_path / "selected.txt"
    def accounting(value):
        return json.dumps({"module": "MODEL_GATEWAY", "record_type": "accounting", "ts": "2026-11-27",
                           "event": "観測\u2028後", "data": {"task_type": "analysis", "quota_account": "fixture",
                                                          "est_cost": {"value": value}}}, ensure_ascii=False)
    before, after = accounting(4), accounting(2.5)
    original = ending.join([before.encode(), damaged, b'{"module":"OTHER"}', b"{bad", after.encode()])
    source.write_bytes(original)
    assert extract_module_logs("MODEL_GATEWAY", log_path=source, out_path=selected) == [before, after]
    assert selected.read_text("utf-8") == before + "\n" + after + "\n"
    assert cost_summary(log_path=source, month="2026-11") == {
        "total_cny": 6.5, "by_task_type": {"analysis": 6.5}, "by_quota_account": {"fixture": 6.5},
        "red_line_cny": 200.0, "within_red_line": True, "record_count": 2,
    }
    assert source.read_bytes() == original
