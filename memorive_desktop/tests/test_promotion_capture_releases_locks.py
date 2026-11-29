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


@pytest.mark.parametrize("fault", ["drift", "unreadable", "existing-lock"])
def test_no_transaction_locks_survive_a_failed_snapshot(tmp_path, monkeypatch, fault):
    owner = coordinator(tmp_path)
    target = owner.run_root / "mirror"
    file = target / "formal_library" / "one.txt"
    file.parent.mkdir(parents=True)
    file.write_bytes(b"before")
    preflight = {"target_effective_hash": promotion.effective_target_hash(target)}
    monkeypatch.setattr(owner, "preflight", lambda **_: (preflight, {}, {}, {}))
    monkeypatch.setattr(owner, "_build_intent", lambda *_: {"promotion_id": "p", "paper_id": "s", "content_hash": "h"})
    monkeypatch.setattr(owner, "_validate_prestate", lambda *_: None)
    paper_lock = target / "locks" / ("paper-" + promotion.hashlib.sha256(b"s").hexdigest() + ".lock")
    if fault == "existing-lock":
        paper_lock.parent.mkdir()
        paper_lock.write_bytes(b"other owner")
    read = Path.read_bytes

    def replace_before_read(path):
        if path == file:
            if fault == "unreadable":
                raise PermissionError("unreadable synthetic file")
            if fault == "drift":
                file.write_bytes(b"changed after the inventory")
        return read(path)

    monkeypatch.setattr(Path, "read_bytes", replace_before_read)
    try:
        result = owner.promote(target_root=target, target_namespace="mirror", bundle_dir=tmp_path,
                               authority_root=tmp_path, approval={}, prestate={})
    except (promotion.PromotionError, OSError) as exc:
        pytest.fail(f"preparation failure escaped with live locks: {exc}")
    assert result.outcome == "BLOCKED" and result.transaction_state == "PRECHECK_BLOCKED"
    assert not (target / "transactions").exists()
    if fault == "existing-lock":
        assert result.error_code == "PROMOTION_IN_PROGRESS"
        assert list(paper_lock.parent.iterdir()) == [paper_lock] and read(paper_lock) == b"other owner"
    else:
        assert result.error_code == "TARGET_PRESTATE_DRIFT"
        assert list(paper_lock.parent.iterdir()) == []
