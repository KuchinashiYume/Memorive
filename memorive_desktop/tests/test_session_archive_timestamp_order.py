"""Archive-backed ordering at a whole second, including official exports in mixed zones."""
import json

import pytest

from memorive.sessions.archive import BrowserLibraryImporter, DeepSeekOfficialImporter, GeminiTakeoutImporter, SessionArchive
from tests.test_browser_capture_successor_repair import _conversation, _library
from tests.test_session_files import FIRST, LONGER, _archive, _folder

WHOLE = "2026-08-28T08:00:00Z"
LATER = "2026-08-28T08:00:00.000001Z"


def _browser(messages, stamp, identity="same", version=4):
    raw = _conversation(capture_method=f"BROWSER_COMPANION_BACKGROUND_TAB_V{version}", messages=messages, updated_at=stamp)
    raw["provider_session_id"] = identity
    payload = _library(raw)
    return BrowserLibraryImporter.parse_payload(payload, raw_bytes=json.dumps(payload).encode())


@pytest.mark.parametrize("sequence", ["newer last", "older last", "successor older"])
def test_browser_archive_keeps_newest_time_and_respects_parser_precedence(tmp_path, sequence):
    if sequence == "newer last":
        first, second = _browser(FIRST, WHOLE), _browser(LONGER, LATER)
    elif sequence == "older last":
        first, second = _browser(LONGER, LATER), _browser(LONGER, WHOLE)
    else:
        first, second = _browser(FIRST, LATER, version=3), _browser(LONGER, WHOLE)
    with _archive(tmp_path) as archive:
        archive.ingest(first)
        receipt = archive.ingest(second)
        assert receipt["applied_count"] == (0 if sequence == "older last" else 1)
        assert archive.get_session("kimi", "same")["updated_at"] == LATER
        assert [m["content"] for m in archive.get_messages("kimi", "same")] == [m["content"] for m in LONGER]
    with SessionArchive(tmp_path / "copy.sqlite3", tmp_path / "snapshots", _folder(tmp_path).parent) as archive:
        assert archive.get_session("kimi", "same")["updated_at"] == LATER


def test_archive_lists_keep_unknown_last_and_distinguish_microseconds(tmp_path):
    stamps = {"z": WHOLE, "a": LATER, "u": "UNKNOWN", "b": LATER.replace("000001", "000002")}
    with _archive(tmp_path) as archive:
        for identity, stamp in stamps.items():
            archive.ingest(_browser(FIRST, stamp, identity))
        for rows in (archive.list_sessions(provider="kimi"), archive.all_sessions()):
            assert [r["provider_conversation_id"] for r in rows] == ["b", "a", "z", "u"]


def test_takeout_orders_equivalent_zones_stably_and_keeps_real_range(tmp_path):
    acts = [("later", LATER), ("first", "2026-08-28T16:59:59+09:00"),
            ("whole", WHOLE), ("same instant", "2026-08-28T17:00:00+09:00")]
    rows = [{"time": stamp, "titleUrl": "https://gemini.google.com/app/lesson",
             "details": [{"name": "request", "value": name}]} for name, stamp in acts]
    rows.append({"time": WHOLE, "titleUrl": "https://gemini.google.com/app/other",
                 "details": [{"name": "request", "value": "second chat"}]})
    path = tmp_path / "activities.json"
    path.write_text(json.dumps(rows), encoding="utf-8")
    batch = GeminiTakeoutImporter.parse(path)
    conversation = batch.conversations[0]
    assert [m.content for m in conversation.messages] == ["first", "whole", "same instant", "later"]
    assert (conversation.title, conversation.created_at, conversation.updated_at) == (
        "first", "2026-08-28T07:59:59Z", LATER)
    assert batch.generated_at == LATER and batch.raw_bytes == path.read_bytes()


def test_official_export_selects_the_latest_branch_and_batch_timestamp(tmp_path):
    root = {"children": ["z", "a"]}
    def leaf(stamp, content):
        return {"children": [], "message": {"inserted_at": stamp, "fragments": [{"type": "REQUEST", "content": content}]}}
    mapping = {"root": root, "z": leaf(WHOLE, "whole"), "a": leaf(LATER, "later")}
    first = {"id": "lesson", "title": "chat", "inserted_at": WHOLE, "updated_at": LATER, "mapping": mapping}
    second = dict(first, id="other", updated_at=WHOLE)
    path = tmp_path / "export.json"
    path.write_text(json.dumps([first, second]), encoding="utf-8")
    batch = DeepSeekOfficialImporter.parse(path)
    assert [m.content for m in batch.conversations[0].messages] == ["later"]
    assert batch.generated_at == LATER
