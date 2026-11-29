"""One unreadable public feed cache does not hide other sources or prevent explicit refresh."""
from datetime import datetime, timezone
import json

import pytest

from memorive.research.briefing.sources import PublicSources, SOURCES
from memorive.research.common import sealed, write


@pytest.fixture
def feeds(tmp_path):
    sources = PublicSources(tmp_path)
    path = sources.root / "openai_news.json"
    path.write_bytes(b"{unfinished")
    good = {"source_id": "fixture", "source": "deepmind_news", "body": "already cached",
            "published_at": "2026-01-01T12:00:00+00:00", "version": "old"}
    stamp = datetime.now(timezone.utc).isoformat()
    write(sources.root / "deepmind_news.json", sealed({"items": [good], "source": "deepmind_news",
          "checked_at": stamp, "fetched_at": stamp, "material_version": "v", "status": "READY"}))
    return sources, path


def test_source_status_can_be_opened_with_a_corrupt_cache(feeds):
    sources, path = feeds
    before = path.read_bytes()
    status = {s["id"]: s for s in sources.cached()}
    assert status["openai_news"]["status"] == "FAILED" and status["openai_news"]["error_code"]
    assert status["deepmind_news"]["item_count"] == 1
    assert status["claude_code_releases"]["status"] == "NOT_FETCHED"
    assert path.read_bytes() == before


@pytest.mark.parametrize("mode", ["refresh", "failed_refresh", "not_selected"])
def test_collect_respects_refresh_scope_and_preserves_healthy_rows(feeds, tmp_path, monkeypatch, mode):
    sources, path = feeds
    raw = path.read_bytes()
    calls = []
    def fetch(url, run, checkpoint):
        calls.append(url)
        if mode == "failed_refresh":
            raise ValueError("AI_SOURCE_HTTP_FAILED")
        return (b"<rss><channel><item><title>Synthetic</title><link>https://openai.com/test</link>"
                b"<pubDate>Thu, 01 Jan 2026 12:00:00 GMT</pubDate><description>Example.</description>"
                b"</item></channel></rss>")
    monkeypatch.setattr(sources, "_fetch", fetch)
    result = sources.collect(["openai_news", "deepmind_news"], "2026-01-01", "2026-01-02", tmp_path,
                             lambda: None, refresh=True, only=[] if mode == "not_selected" else ["openai_news"])
    assert calls == ([] if mode == "not_selected" else [SOURCES["openai_news"]["endpoint"]])
    assert any(row["source_id"] == "fixture" for row in result["materials"])
    if mode == "refresh":
        assert result["failures"] == [] and {m["source"] for m in result["materials"]} == {"openai_news", "deepmind_news"}
        assert json.loads(path.read_bytes())["status"] == "READY"
    else:
        assert [r["source"] for r in result["failures"]] == ["openai_news"]
        assert path.read_bytes() == raw
