"""Which automatic numeric checks a paper gets, and how many (memorive/documents/data_review/policy.py): five
sources of automatic rule each turn off on their own, a limit lowers the automatic checks, rules bound by hand
for the paper are checked whatever the policy says. Without a policy, and with the default one, a paper gets
what it got before. Every number is made up and every expected result can be worked out by hand.
"""
from __future__ import annotations

import pytest

from memorive.documents.data_review.engine import analyze
from memorive.documents.data_review.policy import AUTO_SOURCES, DEFAULT_CHOICE, checked_choice, frozen, policy_of

# One paper with a rule of every automatic source, a plus/minus pair and numeric columns.
SAMPLE = "\n".join([
    "Results: 2 + 3 = 5 in every count. The p-value = 1.2 was printed.",
    "",
    "| Group | n/N (%) |",
    "| --- | --- |",
    "| A | 2/5 (41%) |",
    "",
    "| Unweighted count | Denominator | Percent (nearest) |",
    "| --- | --- | --- |",
    "| 3 | 4 | 75 |",
    "",
    "| Arm | SD |",
    "| --- | --- |",
    "| X | -1.5 |",
    "",
    "Weights were 70.2 ± 3.1 kg.",
    "",
    "SD = 4.0, n = 16, SE = 1.0.",
    "We used SE = SD/√n.",
])
# What each source checks in SAMPLE: (rule type, domain label of a range rule, result).
BY_SOURCE = {
    "printed_arithmetic": [("literal_arithmetic", None, "COMPATIBLE")],             # 2 + 3 = 5
    "table_percentage": [("percentage", None, "INCONSISTENT"),                      # 2/5 is 40%, not 41%
                         ("percentage", None, "COMPATIBLE")],                       # 3/4 is 75%
    "p_domain": [("numeric_domain", "Explicitly marked p-value", "INCONSISTENT")],  # a p-value above 1
    "spread_domain": [("numeric_domain", "SD", "INCONSISTENT")],                    # a negative SD
    "explicit_sd_se": [("sd_se", None, "COMPATIBLE")],                              # 4.0/√16 = 1.0
}


def checked(report):
    return sorted((rule["type"], rule["parameters"].get("domain_label"), check["status"])
                  for rule, check in zip(report["rule_bindings"], report["checks"]))


def policy(sources=AUTO_SOURCES, limit=200):
    return frozen({"auto_sources": list(sources), "max_auto_checks": limit})


def test_without_a_policy_and_with_the_default_one_a_paper_gets_what_it_got_before():
    before = analyze(SAMPLE, source_id="paper")
    assert checked(before) == sorted(row for rows in BY_SOURCE.values() for row in rows)
    assert analyze(SAMPLE, source_id="paper", policy=policy_of({})) == before
    assert analyze(SAMPLE, source_id="paper", policy=policy()) == before


@pytest.mark.parametrize("off", AUTO_SOURCES)
def test_a_source_turned_off_takes_only_its_own_checks_away(off):
    full = analyze(SAMPLE, source_id="paper")
    report = analyze(SAMPLE, source_id="paper", policy=policy(s for s in AUTO_SOURCES if s != off))
    assert checked(report) == sorted(row for source, rows in BY_SOURCE.items() if source != off for row in rows)
    # The numeric descriptions stay: plus/minus pairs, column summaries, counts.
    assert report["numeric_blocks"] == full["numeric_blocks"] and report["descriptions"] == full["descriptions"]


def test_rules_bound_by_hand_go_first_and_the_automatic_limit_says_what_was_left_out():
    text = "We add 2 + 3 = 5 and 4 + 4 = 8."
    by_hand = {"rule_id": "hand-1", "type": "literal_arithmetic",
               "inputs": {"left": "L1:C22", "right": "L1:C26", "reported": "L1:C30"},
               "parameters": {"operation": "+", "percent_result": False, "rounding": "display_precision_envelope"},
               "binding_source": {"kind": "SUBMITTED"}}
    assert len(analyze(text, source_id="paper")["checks"]) == 2
    report = analyze(text, source_id="paper", rules=[by_hand], policy=policy(limit=1))
    assert [rule["rule_id"] for rule in report["rule_bindings"]][1:] == ["hand-1"]
    assert [check["status"] for check in report["checks"]] == ["COMPATIBLE", "COMPATIBLE"]
    assert report["scope"]["automatic_rule_limit_reached"] is True and report["status"] == "COMPLETED_LIMITED"
    # Every automatic source off: the rule bound by hand is still checked.
    alone = analyze(text, source_id="paper", rules=[by_hand], policy=policy(()))
    assert [rule["rule_id"] for rule in alone["rule_bindings"]] == ["hand-1"]
    assert alone["scope"]["automatic_rule_limit_reached"] is False


def test_with_every_source_off_and_nothing_bound_a_paper_gets_its_descriptions_and_no_colour():
    report = analyze(SAMPLE, source_id="paper", policy=policy(()))
    assert (report["checks"], report["color"], report["scope"]["completed_checks"]) == ([], None, 0)
    assert report["descriptions"]["record_count"] == analyze(SAMPLE, source_id="paper")["descriptions"]["record_count"]


@pytest.mark.parametrize("on", [(), *[(source,) for source in AUTO_SOURCES]])
def test_a_source_turned_off_is_not_looked_for_and_a_recheck_looks_for_nothing(on, monkeypatch):
    from memorive.documents.data_review import formats
    made, source_rule = [], formats.source_rule

    def counted(ident, *args, **kwargs):
        made.append(ident)
        return source_rule(ident, *args, **kwargs)
    monkeypatch.setattr(formats, "source_rule", counted)
    full = analyze(SAMPLE, source_id="paper")
    made.clear()
    report = analyze(SAMPLE, source_id="paper", policy=policy(on))
    # Every rule made is one the report checks: none is made for a source turned off and thrown away.
    assert set(made) <= set(report["numeric_review"]["origins"]) and (made or not on)
    assert report["numeric_blocks"] == full["numeric_blocks"] and report["descriptions"] == full["descriptions"]
    made.clear()
    analyze(SAMPLE, source_id="paper", rules=report["rule_bindings"], policy=policy(on), chosen=report["numeric_review"])
    assert made == []  # a card gap recheck checks again what was chosen; it finds nothing new


def test_a_choice_is_checked_and_kept_in_catalog_order():
    assert checked_choice({"auto_sources": ["explicit_sd_se", "printed_arithmetic"], "max_auto_checks": 7}) == {
        "auto_sources": ["printed_arithmetic", "explicit_sd_se"], "max_auto_checks": 7}
    assert checked_choice({"auto_sources": [], "max_auto_checks": 1})["auto_sources"] == []
    for wrong, code in [({"auto_sources": ["guess_groups"], "max_auto_checks": 5}, "SOURCES"),
                        ({"auto_sources": ["p_domain", "p_domain"], "max_auto_checks": 5}, "SOURCES"),
                        ({"auto_sources": "p_domain", "max_auto_checks": 5}, "SOURCES"),
                        ({"auto_sources": [], "max_auto_checks": 0}, "LIMIT"),
                        ({"auto_sources": [], "max_auto_checks": 201}, "LIMIT"),
                        ({"auto_sources": [], "max_auto_checks": True}, "LIMIT"),
                        ({"auto_sources": []}, "SETTINGS")]:
        with pytest.raises(ValueError, match="NUMERIC_REVIEW_" + code):
            checked_choice(wrong)


def test_a_task_reads_its_frozen_policy_and_refuses_one_this_program_would_compute_otherwise():
    assert policy_of(None) == policy_of({"literature_review": {}}) == frozen(DEFAULT_CHOICE)
    kept = policy(["p_domain"], 12)
    assert policy_of({"numeric_review_policy": kept}) == kept
    for changed in ({"version": 2}, {"rule_version": "ExplicitNumericRules-v6"}, {"format_version": "other"},
                    {"max_auto_checks": 0}, {"extra": True}):
        with pytest.raises(ValueError, match="NUMERIC_REVIEW_"):
            policy_of({"numeric_review_policy": dict(kept, **changed)})
