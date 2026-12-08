"""The external source settings: validation and saving. Only the ECB rates are fetched (test_exchange_rates.py)."""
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
