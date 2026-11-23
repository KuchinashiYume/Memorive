"""The window's start-up logs (evidence/webview_startup_<pid>.log) are kept as long as the settings say."""
import os
import time
from pathlib import Path

from memorive.desktop.api import ServiceProcessManager

SOURCE_ROOT = Path(__file__).resolve().parents[1] / "source"


def test_the_background_service_removes_old_logs_where_the_window_writes_them(tmp_path):
    # The folder was guessed two levels above the profile. The profile of a package is four levels below
    # the window's folder (state/private-profiles/<package>/profile), so nothing was ever removed.
    logs = tmp_path / "evidence"
    logs.mkdir()
    old, recent = logs / "webview_startup_1.log", logs / "webview_startup_2.log"
    old.write_text("old", encoding="utf-8")
    recent.write_text("recent", encoding="utf-8")
    os.utime(old, (time.time() - 400 * 86400,) * 2)
    state = tmp_path / "state" / "private-profiles" / "package"
    service = ServiceProcessManager(SOURCE_ROOT, state / "profile", state / "service-runtime", startup_log_folder=logs)
    service.start(60)
    try:
        deadline = time.monotonic() + 30
        while old.exists() and time.monotonic() < deadline:
            time.sleep(0.1)
    finally:
        service.close()
    assert not old.exists() and recent.exists()
