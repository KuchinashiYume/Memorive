"""A rejected receipt must leave its reservation intact so a corrected bill can settle it."""
import math
import pytest
from memorive.models.gateway.reviewer_budget import BudgetBlocked, BudgetLedger


@pytest.mark.parametrize("invalid", [-1.0, float("nan"), float("inf"), -float("inf")])
def test_invalid_settlement_preserves_the_hold_and_blocks_other_spending(invalid):
    ledger = BudgetLedger(3.0, spent_cny=1.0)
    ledger.reserve(task_id="first", conservative_upper_cny=2.0)
    with pytest.raises(ValueError):
        ledger.settle(task_id="first", actual_cny=invalid)
    assert ledger.spent_cny == 1.0 and ledger.reservations == {"first":2.0}
    with pytest.raises(BudgetBlocked):
        ledger.reserve(task_id="other", conservative_upper_cny=1.0)
    result = ledger.settle(task_id="first", actual_cny=0.5)
    assert result["spent_cny"] == 1.5 and ledger.available_cny == 1.5


def test_nan_reservation_cannot_make_subsequent_spending_unbounded():
    ledger = BudgetLedger(2.0)
    with pytest.raises(ValueError):
        ledger.reserve(task_id="first", conservative_upper_cny=math.nan)
    assert ledger.reservations == {}
    with pytest.raises(BudgetBlocked):
        ledger.reserve(task_id="other", conservative_upper_cny=1000)


def test_actual_finite_overspend_remains_recorded_even_when_it_exceeds_the_limit():
    ledger = BudgetLedger(2.0)
    ledger.reserve(task_id="first", conservative_upper_cny=1.5)
    with pytest.raises(BudgetBlocked):
        ledger.settle(task_id="first", actual_cny=3.0)
    assert ledger.spent_cny == 3.0 and ledger.reservations == {}
    with pytest.raises(KeyError):
        ledger.settle(task_id="missing", actual_cny=-1)
