"""The weekly ECB reference-rate refresh and the rates the usage panel reads (settings.exchange_rates)."""
from datetime import datetime, timedelta, timezone
import json

import pytest

from memorive.desktop.settings.ecb_rates import ECB_ENDPOINT, parse_ecb
from memorive.desktop.settings.external_sources import ExternalDataSources
from memorive.desktop.settings.leaderboard import PREF_SCHEMA, LeaderboardService, exchange_rates
from memorive.models.validation.transport import HttpResponse
from memorive.platform.json_files import canonical_sha256


def ecb_file(day=None):
    stamp = (day or datetime.now(timezone.utc).date()).isoformat()
    return ('<gesmes:Envelope xmlns:gesmes="urn:test" xmlns="http://www.ecb.int/vocabulary/2002-08-01/eurofxref">'
            '<Cube><Cube time="' + stamp + '"><Cube currency="USD" rate="1.2"/><Cube currency="CNY" rate="8.4"/>'
            '<Cube currency="JPY" rate="180"/></Cube></Cube></gesmes:Envelope>').encode()


class Transport:
    def __init__(self):
        self.urls = []

    def request(self, **kwargs):
        self.urls.append(kwargs["url"])
        return HttpResponse(status_code=200, body=ecb_file())


@pytest.fixture
def sources(tmp_path, monkeypatch):
    monkeypatch.delenv("MEMORIVE_Desktop_TEST_FIXTURE_MODE", raising=False)
    monkeypatch.delenv("MEMORIVE_TEST_CONSOLE_AUTO_EXECUTION", raising=False)
    return ExternalDataSources(tmp_path / "external_data", transport=Transport(), environment={})


def test_the_weekly_refresh_fetches_only_the_ecb_rates_and_the_usage_panel_reads_them(tmp_path, sources):
    result = sources.refresh_due()
    assert result["updated"] == ["exchange-rates"] and sources.transport.urls == [ECB_ENDPOINT]
    rates = exchange_rates(LeaderboardService(tmp_path), sources)
    assert rates["currency"] == "USD"
    assert rates["fx"]["unitsPerUsd"] == {"USD": 1.0, "CNY": 7.0, "JPY": 150.0}
    assert rates["fx"]["refreshFailed"] is False
    # Within the week nothing is fetched again.
    assert sources.refresh_due()["results"][0]["status"] == "NOT_DUE"
    assert sources.transport.urls == [ECB_ENDPOINT]


def test_the_other_slots_are_kept_but_never_fetched(sources):
    state = sources.get_state()
    assert [row["config"]["source_id"] for row in state["sources"]] == ["artificial-analysis", "epoch-ai", "openrouter", "exchange-rates"]
    with pytest.raises(ValueError, match="EXTERNAL_SOURCE_NOT_REFRESHED"):
        sources.refresh("openrouter", expected_revision=state["revision"])
    assert sources.transport.urls == []


def test_without_saved_rates_the_panel_gets_none(tmp_path, sources):
    assert exchange_rates(LeaderboardService(tmp_path), sources)["fx"] is None


def test_the_parser_converts_to_units_per_dollar_and_refuses_bad_files():
    fixture = ecb_file()
    today = datetime.now(timezone.utc).date()
    assert parse_ecb(fixture)["unitsPerUsd"] == {"USD": 1.0, "CNY": 7.0, "JPY": 150.0}
    invalid = [fixture.replace(b'CNY', b'GBP'), fixture.replace(b'8.4', b'NaN'),
               fixture.replace(b'8.4', b'-1'), fixture.replace(b'8.4', b'0'),
               b'<!DOCTYPE x [<!ENTITY e SYSTEM "file:///not-read">]>' + fixture,
               fixture.replace(b'<Cube currency="CNY" rate="8.4"/>', b'<Cube currency="CNY" rate="8.4"/><Cube currency="CNY" rate="8.5"/>'),
               ecb_file(today + timedelta(days=1)), ecb_file(today - timedelta(days=8))]
    for value in invalid:
        with pytest.raises(ValueError):
            parse_ecb(value)


def test_older_settings_without_the_rate_slot_get_it_added_and_a_disabled_slot_stays_off(sources):
    state = sources._load()
    state["sources"] = state["sources"][:3]
    state["sha256"] = canonical_sha256(state)
    sources.writer.write_json(sources.path, state)
    old = sources.path.read_bytes()
    assert len(sources._load()["sources"]) == 4 and sources.path.read_bytes() == old
    fx = sources._load()["sources"][-1]
    fx["enabled"] = False
    sources.save(fx, expected_revision=0)
    assert sources._load()["sources"][-1]["enabled"] is False
    assert sources.refresh_due()["results"] == [] and sources.transport.urls == []


def test_a_changed_preference_file_is_refused_not_reset(tmp_path):
    service = LeaderboardService(tmp_path)
    value = {"schema_version": PREF_SCHEMA, "revision": 1,
             "preferences": json.loads(json.dumps(service._load()["preferences"]))}
    value["sha256"] = canonical_sha256(value)
    value["preferences"]["currency"] = "JPY"
    service.path.write_text(json.dumps(value), encoding="utf-8")
    with pytest.raises(ValueError, match="CORRUPT"):
        service._load()
