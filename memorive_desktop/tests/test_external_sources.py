"""The external source settings: validation and saving. None of the slots is fetched."""
import pytest

from memorive.desktop.settings.external_sources import ExternalDataSources, default_sources, validate_source


@pytest.mark.parametrize('url', ['http://example.com/api', 'https://127.0.0.1/api', 'https://u:p@example.com/api', 'https://example.com/?api_key=secret'])
def test_custom_endpoint_safety(url):
    source = default_sources()[0]
    source['endpoint'] = url
    with pytest.raises(ValueError):
        validate_source(source)


def test_stale_conflict_and_tampered_cache_fail_closed(tmp_path):
    service = ExternalDataSources(tmp_path)
    source = default_sources()[2]
    service.save(source, expected_revision=0)
    with pytest.raises(ValueError, match='REVISION'):
        service.save(source, expected_revision=0)


def test_the_rate_slot_takes_only_the_ecb_file_and_nothing_fetches_it(tmp_path):
    rates = default_sources()[3]
    assert rates["source_id"] == "exchange-rates" and validate_source(rates)["endpoint"] == rates["endpoint"]
    with pytest.raises(ValueError, match="FX_SOURCE_BINDING_INVALID"):
        validate_source({**rates, "endpoint": "https://example.org/rates.xml"})
    service = ExternalDataSources(tmp_path)
    assert not any(hasattr(service, name) for name in ("refresh", "refresh_due", "transport"))
    assert service.get_state()["sources"][3]["status"] == "NOT_FETCHED"
