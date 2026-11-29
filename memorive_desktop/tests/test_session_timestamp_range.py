"""A bad timestamp in either supported CLI format must not discard its conversation."""
import json

import pytest

from memorive.sessions.controller.common import _iso_timestamp
from memorive.sessions.controller.listing import SessionListingMixin


@pytest.mark.parametrize("stamp", [10**400, -(10**400), "0001-01-01T00:00:00+01:00",
                                   "9999-12-31T23:59:00-02:00", "not a timestamp"])
@pytest.mark.parametrize("provider", ["codex","claude"])
def test_message_survives_an_unrepresentable_timestamp(tmp_path, stamp, provider):
    messages=[]
    for timestamp,text in [(stamp,"first"),("2026-01-01T01:00:00+01:00","second")]:
        if provider == "codex":
            record={"type":"response_item","payload":{"role":"user","type":"message","content":text}}
        else:
            record={"type":"user","message":{"role":"user","content":text}}
        record["timestamp"]=timestamp
        messages.append(record)
    path = tmp_path / "synthetic.jsonl"
    path.write_text("".join(json.dumps(v)+"\n" for v in messages),encoding="utf8")
    rows, completeness = SessionListingMixin._local_message_snapshot(provider,path)
    assert [(r["content"],r["timestamp"]) for r in rows] == [("first","UNKNOWN"),("second","2026-01-01T00:00:00Z")]
    assert completeness["message_count"]==2 and completeness["status"]=="COMPLETE"
    assert _iso_timestamp(stamp,1_000_000_000) == "1970-01-01T00:00:01Z"


@pytest.mark.parametrize("value", [1609459200,1609459200000,"2021-01-01T00:00:00"])
def test_existing_seconds_milliseconds_and_naive_utc(value):
    assert _iso_timestamp(value) == "2021-01-01T00:00:00Z"
