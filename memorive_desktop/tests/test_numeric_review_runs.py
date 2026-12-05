"""A task's data review computed with the automatic checks the task froze (documents/data_review/service.py and
engine.py): the report says what the policy let it check and what it left out, a card-gap recheck checks only what
the first computation chose, the kept computation is found again only for the same policy, and the structure page
checks confirmed cells with the task's policy. Every number is made up.
"""
from __future__ import annotations

from types import SimpleNamespace

from memorive.documents.data_review.engine import analyze
from memorive.documents.data_review.policy import AUTO_SOURCES, frozen
from memorive.documents.data_review.service import ReviewService
from memorive.documents.data_review.store import render

TWO_SUMS = "We add 2 + 3 = 5 and 4 + 4 = 9."


def policy(sources=AUTO_SOURCES, limit=200):
    return frozen({"auto_sources": list(sources), "max_auto_checks": limit})


def test_the_report_says_what_each_source_checked_and_what_the_limit_left_out():
    report = analyze(TWO_SUMS, source_id="paper", policy=policy(["printed_arithmetic", "p_domain"], 1))
    review = report["numeric_review"]
    assert report["schema_version"] == "LiteratureDataReport-v2"
    assert review["policy"] == policy(["printed_arithmetic", "p_domain"], 1)
    assert review["sources"]["printed_arithmetic"] == {"enabled": True, "found": 2, "replaced_by_hand": 0, "selected": 1,
                                                       "completed": 1, "left_by_limit": 1}
    assert review["sources"]["table_percentage"] == {"enabled": False, "found": 0, "replaced_by_hand": 0, "selected": 0,
                                                     "completed": 0, "left_by_limit": 0}
    assert review["automatic_rule_limit_reached"] is True and review["submitted"] == {"selected": 0, "completed": 0}
    assert set(review["origins"].values()) == {"printed_arithmetic"}


def test_a_card_gap_recheck_checks_again_only_what_was_chosen_with_its_sources_and_limit():
    first = analyze(TWO_SUMS, source_id="paper", policy=policy(limit=1))
    again = analyze(TWO_SUMS, source_id="paper", rules=first["rule_bindings"], policy=policy(limit=1),
                    chosen=first["numeric_review"])
    assert [rule["rule_id"] for rule in again["rule_bindings"]] == [rule["rule_id"] for rule in first["rule_bindings"]]
    assert again["numeric_review"]["origins"] == first["numeric_review"]["origins"]
    assert again["numeric_review"]["sources"] == first["numeric_review"]["sources"]
    assert again["scope"]["automatic_rule_limit_reached"] is True
    # Checked as bound rules instead, the chosen one would leave room for the other sum, 4 + 4 = 9.
    plain = analyze(TWO_SUMS, source_id="paper", rules=first["rule_bindings"], policy=policy(limit=1))
    assert len(plain["rule_bindings"]) == 2


def test_a_recheck_of_a_report_from_before_keeps_its_rules_and_says_nothing_of_their_sources():
    first = {key: value for key, value in analyze(TWO_SUMS, source_id="paper").items() if key != "numeric_review"}
    again = analyze(TWO_SUMS, source_id="paper", rules=first["rule_bindings"], policy=policy(),
                    chosen={"origins": None, "automatic_rule_limit_reached": False})  # as card_ready gives it
    assert "numeric_review" not in again  # its automatic rules are not counted as bound by hand
    assert [rule["rule_id"] for rule in again["rule_bindings"]] == [rule["rule_id"] for rule in first["rule_bindings"]]
    assert [check["status"] for check in again["checks"]] == [check["status"] for check in first["checks"]]


def test_a_rule_bound_by_hand_in_place_of_an_automatic_one_is_counted_as_found_and_not_as_left_out():
    automatic = analyze(TWO_SUMS, source_id="paper")["rule_bindings"]
    by_hand = dict(automatic[0], binding_source={"kind": "SUBMITTED"})  # the same id, bound by hand
    review = analyze(TWO_SUMS, source_id="paper", rules=[by_hand], policy=policy(limit=1))["numeric_review"]
    assert review["sources"]["printed_arithmetic"] == {"enabled": True, "found": 2, "replaced_by_hand": 1, "selected": 1,
                                                       "completed": 1, "left_by_limit": 0}
    assert review["submitted"] == {"selected": 1, "completed": 1} and review["automatic_rule_limit_reached"] is False


def test_the_kept_computation_is_found_again_only_for_the_same_policy():
    def state(**config):
        return {"raw_sha256": "A" * 64, "config": {"literature_review": {"data_bindings": []}, **config}}

    key = lambda value: ReviewService._base(None, value)[2]
    a, b = policy(["p_domain"], 5), policy(["p_domain"], 6)
    assert key(state(numeric_review_policy=a)) == key(state(numeric_review_policy=a, document_structure={"mode": "off"}))
    assert key(state(numeric_review_policy=a)) != key(state(numeric_review_policy=b))
    assert key(state()) == key(state(numeric_review_policy=policy()))  # a task frozen before the choice existed


def test_a_new_report_shows_its_automatic_checks_and_an_earlier_report_renders_as_it_did():
    report = analyze(TWO_SUMS, source_id="paper", policy=policy(["printed_arithmetic"], 1))
    report["language_context"] = {"effective_output_locale": "en-US"}
    text = render(report)
    assert "## Automatic checks" in text and "- Printed arithmetic: 1 chosen, 1 completed, 1 left out by the limit" in text
    assert "- Percentage tables: turned off" in text
    earlier = {key: value for key, value in report.items() if key != "numeric_review"}
    assert "Automatic checks" not in render(earlier)


def test_the_structure_page_checks_confirmed_cells_with_the_tasks_policy():
    kept = policy(["spread_domain"], 3)
    asked = {}
    review = SimpleNamespace(
        worker=SimpleNamespace(facade=SimpleNamespace(get_job=lambda job_id: {
            "snapshots": {"workflow_config": {"content": {"numeric_review_policy": kept}}}})),
        structure=SimpleNamespace(numeric_review=lambda **params: asked.update(params) or "checked"))
    # A policy sent by the page is not the task's: the task's replaces it.
    assert ReviewService.call(review, "structure.numeric_review", {"job_id": "job-1", "policy": policy()}) == "checked"
    assert asked == {"job_id": "job-1", "policy": kept}
