"""Archive, managed source and last-import marker describe the same selected file revision."""
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

from browser_companion_support import companion
from tests.test_universal_current_page_capture import _controller, _current_page_bundle


@pytest.mark.parametrize("legacy", [False, True])
@pytest.mark.parametrize("replace_file", [False, True])
def test_picker_retains_exact_bytes_that_the_controller_imported(tmp_path, monkeypatch, replace_file, legacy):
    api = companion()
    api.profile_root = tmp_path / "profile"
    api.source_root = Path(__file__).resolve().parents[1] / "source"
    api.system_effects_enabled = False
    synthetic_home = tmp_path / "home"
    (synthetic_home / "Downloads").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: synthetic_home))
    original = ([dict(titleUrl="https://gemini.google.com/app/synthetic", time="2025-01-01T00:00:00Z",
                      details=[dict(name="request", value="Question"), dict(name="response", value="Answer")])]
                if legacy else _current_page_bundle())
    source = tmp_path / "selected.json"
    initial = bytes.fromhex("EF BB BF") + json.dumps(original, ensure_ascii=False, indent=2).encode()
    source.write_bytes(initial)
    newer = b'{"different":true}'
    api.window = SimpleNamespace(create_file_dialog=lambda *args, **kwargs: (str(source),))
    monkeypatch.setitem(sys.modules, "webview", SimpleNamespace(FileDialog=SimpleNamespace(OPEN="OPEN")))
    sessions = _controller(tmp_path)
    opened = []
    def ingest(path):
        opened.append(path)
        receipt = sessions.import_session_file(path)
        if replace_file:
            pending = tmp_path / "new.json"
            pending.write_bytes(newer)
            pending.replace(source)
        return receipt
    api.sessions = SimpleNamespace(import_session_file=ingest)
    receipt = api.import_browser_sessions_file()
    assert receipt["status"] == "PASS" and receipt["imported_count"] == 1
    assert (receipt["source_name"], receipt["source_bytes"]) == (source.name, len(initial))
    managed = Path(receipt["managed_copy"])
    assert managed.read_bytes() == initial
    assert source.read_bytes() == (newer if replace_file else initial)
    digest = hashlib.sha256(initial).hexdigest().upper()
    assert receipt["source_sha256"] == digest
    state = json.loads(api._browser_companion_state_path().read_text("utf8"))
    assert state["imported_bundle_sha256s"] == [digest]
    assert opened[0].name == source.name
    if opened[0] != source:
        assert not opened[0].exists()
