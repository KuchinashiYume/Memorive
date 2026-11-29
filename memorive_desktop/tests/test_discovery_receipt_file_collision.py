from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

from modules.literature_discovery.test_live_metadata_transport import FakeResponse, SCHEMA_PATH, base
from memorive.research.discovery import live_metadata_transport as transport


def deliver(target, body, seen):
    policy, query, pre = base()
    def parse(data):
        seen.append(data)
        return {"records": []}
    return transport.execute_get(provider="CROSSREF", query=query, pre_send_receipt=pre,
        response_path=target, receipt_validator=transport.ReceiptValidator(SCHEMA_PATH),
        parser=parse, policy=policy, opener=lambda *args: FakeResponse(body),
        timestamp=lambda: "2026-08-12T00:00:01+09:00")


def assert_unpublished(pair):
    terminal, parsed = pair
    assert parsed is None and terminal["call_status"] == "ERROR"
    assert terminal["error_code"] == "IMMUTABLE_RESPONSE_PATH_EXISTS"
    assert terminal["parser"]["status"] == "NOT_RUN"
    assert terminal["response"]["response_path"] is None
    assert terminal["response"]["raw_response_sha256"] is None


def test_an_existing_response_never_supplies_the_new_receipts_path(tmp_path):
    target = tmp_path / "raw.json"
    target.write_bytes(b'{"prior":true}')
    seen = []
    assert_unpublished(deliver(target, b'{"new":true}', seen))
    assert not seen and target.read_bytes() == b'{"prior":true}'


def test_two_responses_competing_for_a_path_publish_once(tmp_path, monkeypatch):
    target = tmp_path / "raw.json"
    slow_bytes, fast_bytes = b'{"slow":1}', b'{"fast":2}'
    reached, resume = Event(), Event()
    def guard(original):
        def publish(src, dst, *args, **kwargs):
            if Path(dst) == target and Path(src).read_bytes() == slow_bytes:
                reached.set()
                assert resume.wait(12)
            return original(src, dst, *args, **kwargs)
        return publish
    for name in ("rename", "replace", "link"):
        monkeypatch.setattr(transport.os, name, guard(getattr(transport.os, name)))
    seen = []
    with ThreadPoolExecutor(max_workers=1) as workers:
        slow = workers.submit(deliver, target, slow_bytes, seen)
        try:
            assert reached.wait(12)
            completed, parsed = deliver(target, fast_bytes, seen)
            assert completed["call_status"] == "SUCCESS" and parsed == {"records": []}
            assert Path(completed["response"]["response_path"]).read_bytes() == fast_bytes
        finally:
            resume.set()
        assert_unpublished(slow.result(timeout=12))
    assert target.read_bytes() == fast_bytes and seen == [fast_bytes]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["raw.json"]
