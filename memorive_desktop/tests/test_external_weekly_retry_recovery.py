from datetime import datetime, timedelta, timezone

import pytest

from memorive.desktop.settings.external_sources import ExternalDataSources, default_sources
from memorive.models.validation.transport import HttpResponse


class Metadata:
    def __init__(self):
        self.calls = 0
        self.status = 401

    def request(self, **kwargs):
        self.calls += 1
        return HttpResponse(self.status, b'{"schema_version":"ExternalModelReference-v1","data":[{"model_id":"m","metrics":{"x":1}}]}')


@pytest.mark.parametrize("reopen,days,expected", [(False, 6, "NOT_DUE"), (False, 7, "PASS"), (False, 12, "PASS"),
                                                 (True, 6, "NOT_DUE"), (True, 7, "PASS")])
def test_failed_weekly_source_recovers_at_next_window(tmp_path, reopen, days, expected):
    transport = Metadata()
    service = ExternalDataSources(tmp_path, transport=transport, environment={})
    config = default_sources()[0]
    config.update(format="REFERENCE_JSON_V1", endpoint="https://fixture.example/reference")
    service.save(config, expected_revision=0)
    when = datetime(2025, 5, 5, tzinfo=timezone.utc)
    first = service.refresh(config["source_id"], expected_revision=1, _now=when, _automatic=True)
    assert first["status"] == "ERROR" and transport.calls == 1
    if reopen:
        service = ExternalDataSources(tmp_path, transport=transport, environment={})
    transport.status = 200
    result = service.refresh(config["source_id"], expected_revision=1,
                             _now=when + timedelta(days=days), _automatic=True)
    assert result["status"] == expected
    assert transport.calls == (2 if expected == "PASS" else 1)
