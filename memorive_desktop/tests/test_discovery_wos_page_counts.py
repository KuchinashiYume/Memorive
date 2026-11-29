"""The discovery collector advances by raw WoS hits, including skipped rows."""
import json
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

from memorive.research.common import read, sealed, write
from memorive.research.discovery import acquisition, transport
from memorive.research.discovery.query_plan import request_options


@pytest.mark.parametrize("usable,total,expected_second", [
    (0, 3, True), (1, 3, True), (2, 3, True), (1, 2, False), (0, None, True),
])
def test_skipped_rows_preserve_the_next_source_page(tmp_path, monkeypatch, usable, total, expected_second):
    monkeypatch.setattr(transport, "_last", {})
    monkeypatch.setattr(transport, "time", SimpleNamespace(time=lambda: 50000, monotonic=lambda: 10000))
    monkeypatch.setenv("WOS_API_KEY", "synthetic")
    stop = Event()
    pages = []
    def request(**kwargs):
        page = int(parse_qs(urlsplit(kwargs["url"]).query)["page"][0])
        pages.append(page)
        hits = [{"uid": "WOS:" + str(n), "title": "Test title " + str(n)} for n in range(usable)]
        hits += [{} for _ in range(2 - usable)]
        if page == 2:
            hits = [{"uid": "WOS:last", "title": "Second-page test title"}]
        return transport.MetadataResponse(200, json.dumps({"metadata": {"total": total}, "hits": hits}).encode(), {})
    client = transport.MetadataClient(tmp_path, lambda: {"proxy_mode": "NONE"}, SimpleNamespace(request=request))
    # Different pages normally wait under the provider rate limiter. Time and wait are synthetic.
    client_stop = SimpleNamespace(is_set=stop.is_set, wait=lambda delay: False)
    runtime = SimpleNamespace(client=client, stop=client_stop, update_state=lambda *args, **kwargs: None,
                              run_path=lambda run_id: tmp_path / "runs" / run_id)
    options = request_options(as_of="2026-01-01")
    options["limits"].update(page_size=2, max_pages_per_query=2)
    params = {"sources": ["web-of-science"], "discovery_options": options}
    direction = {"id": "direction-sim", "name": "Test", "query": "Test", "revision": 1, "channels": ["CORE"]}
    def collect(run):
        return acquisition.collect(runtime, run, params, [direction], {"CORE": 1})
    fetched, failures, observations, *_ = collect("one")
    assert not failures
    assert pages == ([1, 2] if expected_second else [1])
    assert len(observations) == usable + int(expected_second)
    assert fetched[0]["raw_count"] == 2
    assert len(fetched[0]["skipped_records"]) == 2 - usable
    assert fetched[0]["next_cursor"] == (2 if expected_second else None)
    receipt = read(tmp_path / "runs/one/requests/metadata-0001.result.json")
    assert receipt["record_count"] == usable and receipt["raw_record_count"] == 2
    # A pre-fix 24-hour cache entry counted normalized rows and dropped the next page.
    for path in (tmp_path / "cache").glob("*.json"):
        saved = read(path)
        if saved["result"]["effective_query"]["page"] == 1:
            saved["result"].update(raw_count=usable, next_cursor=None if usable < 2 else fetched[0]["next_cursor"])
            write(path, sealed(saved))
    previous_pages = list(pages)
    warm, failures, observations, *_ = collect("two")
    assert not failures and pages == previous_pages
    assert len(observations) == usable + int(expected_second)
    assert [row["raw_count"] for row in warm] == [row["raw_count"] for row in fetched]
    assert all(row["cache_hit"] and not row["external_call_performed"] for row in warm)


def test_a_short_page_of_incomplete_records_remains_the_last_page(tmp_path, monkeypatch):
    monkeypatch.setenv("WOS_API_KEY", "synthetic")
    monkeypatch.setattr(transport, "_last", {})
    fake = SimpleNamespace(request=lambda **kwargs: transport.MetadataResponse(200, b'{"hits":[{}]}', {}))
    client = transport.MetadataClient(tmp_path, lambda: {}, fake)
    result = client.fetch("WEB-OF-SCIENCE", "x", 2, "one", "one", Event())
    assert (result["raw_count"], result["records"], result["next_cursor"]) == (1, [], None)
