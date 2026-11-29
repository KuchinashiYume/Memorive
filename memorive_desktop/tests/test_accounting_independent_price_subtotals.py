"""A foreign estimate without an exchange rate cannot hide a known native payment, or vice versa."""
from datetime import datetime, timezone
import pytest

from memorive.desktop.accounting.product_controller import AccountingProductController
from test_accounting_integration import LocalModels, _settings, _write


@pytest.mark.parametrize(("actual", "estimated", "expected"), [
    (("USD", "2"), ("JPY", "3"), ("2", None, None)),
    (("JPY", "2"), ("USD", "3"), (None, "3", None)),
    (("USD", "0"), ("JPY", "3"), ("0", None, None)),
    (("USD", "2"), ("USD", "3"), ("2", "3", "5")),
    (("JPY", "0"), ("USD", "3"), (None, "3", None)),
])
def test_known_cost_category_matches_its_daily_measure(tmp_path, actual, estimated, expected):
    when = datetime.now(timezone.utc).isoformat()
    exam = tmp_path / "exam"
    for i, (category, (currency, value)) in enumerate((("actual", actual), ("estimated", estimated))):
        _write(exam / "model_call_ledger" / "executions" / f"{i}.post.json",
               {"profile_ref": "api:deepseek:flash", "execution_id": str(i), "recorded_at": when,
                "status": "PASS", "token_usage": {"prompt_tokens": 1, "completion_tokens": 1},
                f"{category}_cost_{currency.lower()}": value})
    panel = AccountingProductController(settings_provider=_settings, local_model_registry=LocalModels(),
        leaderboard_provider=lambda: {"preferences": {"currency": "USD"}}, exam_root=exam, core_root=tmp_path / "core")
    result = panel.call("accounting.get_projection_v3", {"time_range": "7D"})
    display = result["cost_display"]
    assert result["attempt_count"] == 2
    assert tuple(display[k] for k in ("actual_cost", "estimated_cost", "assessable_cost")) == expected
    [measure] = [m for d in result["series"] for m in d["measures"] if m["request_count"]]
    assert (measure["display_actual_cost"], measure["display_estimated_cost"]) == expected[:2]
