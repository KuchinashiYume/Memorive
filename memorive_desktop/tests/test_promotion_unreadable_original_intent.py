from pathlib import Path
import json
import pytest

from memorive.research.recommendations import knowledge_promotion_cross_atomic_card_promotion as promotion


def coordinator(tmp_path):
    repo = tmp_path / "repo"
    contracts = repo / "项目文档" / "Discovery_文献发现" / "10_模块契约"
    contracts.mkdir(parents=True)
    (contracts / "fixturePromotionFailureReceipt_r0.1.schema.json").write_text("{}", encoding="utf-8")
    return promotion.AtomicCardPromotionCoordinator(
        run_root=tmp_path / "run", repo_root=repo, contract_root=contracts,
        protected_roots=(), event_time="2026-01-01T00:00:00Z")


@pytest.mark.parametrize("raw", [b"{", b"[]", b"\xff", None])
def test_replay_preserves_blocked_result_for_unreadable_intent(tmp_path, raw):
    owner = coordinator(tmp_path)
    target = owner.run_root / "target"
    tx = target / "transactions" / "p1"
    tx.mkdir(parents=True)
    ledger = {"schema_version": "memorive.discovery.analysis.idempotency-ledger.v1",
              "promotions": {"p1": {"state": "COMMITTED", "intent_hash": "bound"}}}
    (tx.parent / "idempotency_ledger.json").write_text(json.dumps(ledger), encoding="utf-8")
    if raw is not None:
        (tx / "intent.json").write_bytes(raw)
    try:
        result = owner.promote(bundle_dir=tmp_path, authority_root=tmp_path, approval={"promotion_id": "p1"},
                               prestate={}, target_root=target, target_namespace="test-mirror")
    except ValueError as exc:
        pytest.fail(f"unreadable original intent escaped replay: {exc}")
    assert result.outcome == "BLOCKED" and result.error_code == "UNFINISHED_JOURNAL_BLOCKED"
    assert result.transaction_state == "PRECHECK_BLOCKED" and result.promotion_id == "p1"
    assert not (target / "locks").exists()
    assert json.loads((tx.parent / "idempotency_ledger.json").read_bytes()) == ledger
