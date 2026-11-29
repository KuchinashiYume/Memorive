"""A newer download at the original name must survive cleanup of the preceding capture."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from browser_companion_support import companion


@pytest.mark.parametrize("previously_imported", [False, True])
def test_replacement_at_download_name_stays_for_next_import(tmp_path, previously_imported):
    api = companion()
    api.source_root = Path(__file__).resolve().parents[1] / "source"
    api.profile_root = tmp_path / "profile"
    incoming = tmp_path / "Downloads" / "Memorive会话桥接"
    incoming.mkdir(parents=True)
    original = b'{"generated_at":"2026-01-01T01:01:00Z","conversations":["first"]}'
    later = b'{"generated_at":"2026-01-01T01:02:00Z","conversations":["second"]}'
    selected = incoming / "memorive-session-library-universal-parts.json"
    selected.write_bytes(original)
    api._browser_session_download_roots = lambda: [incoming]
    ingested = []
    def consume(path):
        ingested.append(path.read_bytes())
        return {"status": "PASS", "imported_count": 1}
    api.sessions = SimpleNamespace(import_session_file=consume)
    if previously_imported:
        assert api.sync_browser_sessions_from_downloads()["moved_download_count"] == 1
        selected.write_bytes(original)
    retain = api._retain_browser_session_artifact
    def replace_after_retaining(source, data):
        retained = retain(source, data)
        swap = incoming / "replacement.tmp"
        swap.write_bytes(later)
        swap.replace(selected)
        return retained
    api._retain_browser_session_artifact = replace_after_retaining

    receipt = api.sync_browser_sessions_from_downloads()
    assert (receipt["moved_download_count"], selected.exists()) == (0, True)
    assert selected.read_bytes() == later
    assert ingested == [original]
    api._retain_browser_session_artifact = retain
    second = api.sync_browser_sessions_from_downloads()
    assert second["imported_file_count"] == second["moved_download_count"] == 1
    assert ingested == [original, later]
    assert {p.read_bytes() for p in Path(second["managed_directory"]).glob("*.json")} == {original, later}
