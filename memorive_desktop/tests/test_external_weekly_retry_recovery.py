"""A failed weekly ECB rate fetch waits for the next weekly window, also after the program reopens."""
from datetime import datetime, timedelta, timezone

import pytest

from memorive.desktop.settings.external_sources import ExternalDataSources
from memorive.models.validation.transport import HttpResponse


class Rates:
    def __init__(self):
        self.calls = 0
        self.status = 401

    def request(self, **kwargs):
        self.calls += 1
        stamp = datetime.now(timezone.utc).date().isoformat()
        return HttpResponse(self.status, ('<e xmlns="http://www.ecb.int/vocabulary/2002-08-01/eurofxref"><Cube><Cube time="' + stamp
                                          + '"><Cube currency="USD" rate="1.2"/><Cube currency="CNY" rate="8.4"/>'
                                          '<Cube currency="JPY" rate="180"/></Cube></Cube></e>').encode())


@pytest.mark.parametrize("reopen,days,expected", [(False, 6, "NOT_DUE"), (False, 7, "PASS"), (False, 12, "PASS"),
                                                 (True, 6, "NOT_DUE"), (True, 7, "PASS")])
def test_failed_weekly_source_recovers_at_next_window(tmp_path, reopen, days, expected):
    transport = Rates()
    service = ExternalDataSources(tmp_path, transport=transport, environment={})
    when = datetime.now(timezone.utc) - timedelta(days=30)
    first = service.refresh("exchange-rates", expected_revision=0, _now=when, _automatic=True)
    assert first["status"] == "ERROR" and transport.calls == 1
    if reopen:
        service = ExternalDataSources(tmp_path, transport=transport, environment={})
    transport.status = 200
    result = service.refresh("exchange-rates", expected_revision=0,
                             _now=when + timedelta(days=days), _automatic=True)
    assert result["status"] == expected
    assert transport.calls == (2 if expected == "PASS" else 1)
