"""The payload and SHA returned by the native file picker describe the same bounded UTF-8 file."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import sys

import pytest

from memorive.desktop.api.settings_page import SettingsPageMixin


def picker(monkeypatch, tmp_path, selection):
    monkeypatch.setitem(sys.modules, "webview", SimpleNamespace(FileDialog=SimpleNamespace(OPEN="open")))
    api = SettingsPageMixin()
    api._window = SimpleNamespace(create_file_dialog=lambda *args, **kwargs: selection)
    api._effective_directory = lambda role: tmp_path
    api._current_preferences = lambda: {"language": "zh-CN"}
    return api


def test_file_swap_between_reads_preserves_selected_json_identity(monkeypatch, tmp_path):
    original = b'{ "value": "first" }\r\n'
    changed = b'{"value":"replacement"}'
    path = tmp_path / "settings.json"
    path.write_bytes(original)
    api = picker(monkeypatch, tmp_path, [str(path)])
    calls = []
    original_open = Path.open

    def observed_open(target, *args, **kwargs):
        handle = original_open(target, *args, **kwargs)
        if target.name != path.name or args and "r" not in args[0]:
            return handle
        @contextmanager
        def switch_on_close():
            with handle:
                yield handle
            calls.append(target.name)
            if len(calls) == 1:
                replacement = tmp_path / "next"
                replacement.write_bytes(changed)
                replacement.replace(path)
        return switch_on_close()

    monkeypatch.setattr(Path, "open", observed_open)
    result = api.import_redacted_settings_file()
    assert result["payload"] == json.loads(original)
    assert result["source_sha256"] == hashlib.sha256(original).hexdigest().upper()
    assert calls == [path.name]


@pytest.mark.parametrize(("raw", "error"), [(b"[]", "SETTINGS_IMPORT_OBJECT_REQUIRED"), (b"x" * (4*1024*1024 + 1), "SETTINGS_IMPORT_FILE_INVALID")], ids=["array", "too-large"])
def test_import_rejects_nonobject_and_large_file(tmp_path, monkeypatch, raw, error):
    path = tmp_path / "settings.json"
    path.write_bytes(raw)
    with pytest.raises(ValueError, match=error):
        picker(monkeypatch, tmp_path, [str(path)]).import_redacted_settings_file()


def test_picker_cancel(tmp_path, monkeypatch):
    assert picker(monkeypatch, tmp_path, []).import_redacted_settings_file()["status"] == "CANCELLED"


@pytest.mark.parametrize("raw", [b'\xef\xbb\xbf{}', "{}".encode("utf-16"), b'\xff'], ids=["bom", "utf16", "bad_utf8"])
def test_picker_keeps_original_utf8_contract(monkeypatch, tmp_path, raw):
    path = tmp_path / "settings.json"
    path.write_bytes(raw)
    with pytest.raises((UnicodeDecodeError, json.JSONDecodeError)):
        picker(monkeypatch, tmp_path, [str(path)]).import_redacted_settings_file()
