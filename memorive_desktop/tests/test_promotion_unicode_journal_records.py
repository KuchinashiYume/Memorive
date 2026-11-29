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


@pytest.mark.parametrize("value", ["one\u2028two", "one\u2029two", "one\u0085two", "ordinary"])
def test_writer_journal_round_trip(tmp_path, value):
    owner = coordinator(tmp_path)
    owner._schema_paths[promotion.JOURNAL_SCHEMA].write_text('{"type":"object"}', encoding="utf-8")
    path = owner.run_root / "journal.jsonl"
    first = owner._append_journal(path, promotion_id="p", intent_hash="h", state="PREPARED",
                                  event="one", evidence={"name": value})
    try:
        second = owner._append_journal(path, promotion_id="p", intent_hash="h", state="COMMITTING",
                                       event="two", evidence={})
    except promotion.PromotionError as exc:
        pytest.fail(f"writer could not read its own journal row: {exc}")
    raw = path.read_bytes()
    assert raw == promotion.canonical_bytes(first) + b"\n" + promotion.canonical_bytes(second) + b"\n"
    path.write_bytes(raw.replace(b"\n", b"\r\n"))
    assert owner._journal_entries(path, expected_promotion_id="p", expected_intent_hash="h") == [first, second]
    with path.open("ab") as stream:
        stream.write(b"bad\n")
    with pytest.raises(promotion.PromotionError) as error:
        owner._journal_entries(path)
    assert error.value.code == "UNFINISHED_JOURNAL_BLOCKED"
