"""Exercise the response file and its downstream readers with an in-memory provider."""
import json
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest

from memorive.research.discovery import transport


@pytest.mark.parametrize("case", ["crossref", "arxiv", "wos", "second write fails", "first write fails",
                                  "http", "cancelled", "malformed", "envelope", "empty", "early"])
def test_response_is_persisted_once_per_request(tmp_path, monkeypatch, record_property, case):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(transport, "now", lambda: "2026-06-01T01:02:03+00:00")
    monkeypatch.setattr(transport, "time", SimpleNamespace(time=lambda: 100000, monotonic=lambda: 12000))
    monkeypatch.setattr(transport, "_last", {})
    monkeypatch.setenv("WOS_API_KEY", "fixture-value")
    stop = Event()
    provider = {"wos": "WEB-OF-SCIENCE", "arxiv": "ARXIV"}.get(case, "CROSSREF")
    item = {"title": ["研究"], "DOI": "10.1234/local"}
    rows = [] if case == "empty" else [item, item] if case == "envelope" else [item]
    wire = json.dumps({"status": "ok", "message": {"items": rows}}).encode()
    if case == "wos":
        wire = b'{"hits":[{"uid":"WOS:1","title":"Synthetic"}],"metadata":{"total":1}}'
    if case == "arxiv":
        wire = b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>https://arxiv.org/abs/2601.00001</id><title>Synthetic</title></entry></feed>'
    if case == "malformed":
        wire = b'['
    calls = []
    def request(**kwargs):
        calls.append(kwargs["url"])
        if case == "cancelled":
            stop.set()
        return transport.MetadataResponse(503 if case == "http" else 200, wire, {})
    original_write = Path.write_bytes
    writes = []
    def capture(path, data):
        if path.suffix == ".response":
            writes.append(data)
            if case == "first write fails" or case == "second write fails" and len(writes) == 2:
                original_write(path, b"")
                raise OSError("synthetic write failure")
        return original_write(path, data)
    monkeypatch.setattr(Path, "write_bytes", capture)
    if case == "early":
        stop.set()
    client = transport.MetadataClient(Path("research"), lambda: {"proxy_mode": "NONE"}, SimpleNamespace(request=request))
    def fetch(call_id):
        try:
            return client.fetch(provider, "local", 1, "run", call_id, stop)
        except ValueError as exc:
            return {"error": type(exc).__name__, "code": str(exc)}
    first = fetch("a")
    second = fetch("b") if "error" not in first else None
    files = {p.as_posix(): p.read_bytes().hex() for p in Path("research").rglob("*") if p.is_file()}
    record_property("full_result", json.dumps([first, second, calls, files], sort_keys=True))
    record_property("response_writes", len(writes))
    expected_error = {"early": "RESEARCH_CANCELLED", "cancelled": "RESEARCH_CANCELLED", "http": "SOURCE_HTTP_503",
                      "malformed": "SOURCE_SCHEMA_DRIFT", "envelope": "SOURCE_RECORD_ENVELOPE_EXCEEDED"}
    if case == "early":
        assert not writes and not calls and not files
    else:
        receipt = Path("research/runs/run/requests/a.result.json")
        terminal = json.loads(receipt.read_bytes())
        assert len(calls) == len(writes) == 1
        assert terminal["response_bytes"] == len(wire)
        raw = receipt.with_name("a.response")
        assert raw.read_bytes() == (b"" if case == "first write fails" else wire)
        if case == "first write fails":
            assert first["code"] == terminal["error_code"]
            assert terminal["status"] == "FAILED"
        elif case not in expected_error:
            assert terminal["status"] == "SUCCEEDED"
            assert second == dict(first, cache_hit=True, external_call_performed=False)
    if case in expected_error:
        assert first == {"error": "ValueError", "code": expected_error[case]}
