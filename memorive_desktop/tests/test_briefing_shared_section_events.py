import pytest

from memorive.research.reports import api_briefing, digest as builder
from tests.modules.research_reports.test_07_api_briefing import _digest, _narrative, _response, TITLES


@pytest.mark.parametrize("kind,mode", [("weekly", "shared"), ("monthly", "shared"),
                                       ("weekly", "unknown_title"), ("monthly", "single")])
def test_paid_narrative_shared_events_use_the_named_eligible_section(kind, mode):
    titles = TITLES[kind]
    item = {"event_id": "RE-ONE", "source_system": "ARTIFACT_REGISTRY",
            "source_record_ref": "source_snapshot/registry.jsonl#line=1", "subject_refs": ["entity"],
            "occurred_at": "2026-08-08T09:00:00+08:00", "observed_at": "2026-08-08T09:01:00+08:00",
            "status_axis": "artifact_registry", "to_state": "recorded", "verification_status": "not_applicable",
            "evidence_refs": ["fixture-1"], "display_text": "Synthetic event",
            kind + "_categories": [titles[0]] if mode == "single" else titles[:2]}
    digest = _digest(kind)
    digest["sections"] = builder._sections(kind, [item])
    calls = []
    profile = api_briefing.PROFILES[kind]
    def fake(slot, payload):
        calls.append(slot)
        narrative = _narrative(payload["memorive_contract"])
        if mode == "unknown_title":
            narrative["section_summaries"][0]["section_title"] = "unresolved section"
        narrative["section_summaries"].reverse()
        return _response(narrative, profile.provider, profile.model)
    if mode == "unknown_title":
        with pytest.raises(api_briefing.BriefingApiError, match="NARRATIVE_SECTION_EVENT_REF_INVALID"):
            api_briefing.run_api_briefing(digest=digest, model_call=fake)
    else:
        result = api_briefing.run_api_briefing(digest=digest, model_call=fake)
        assert result.status == api_briefing.GENERATED
        rows = result.narrative["section_summaries"]
        assert [r["section_title"] for r in rows] == titles
        expected = 1 if mode == "single" else 2
        assert [r["event_ids"] for r in rows] == [["RE-ONE"]] * expected + [[]] * (len(titles) - expected)
    assert calls == [profile.slot]
