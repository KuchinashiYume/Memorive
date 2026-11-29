"""A second controller must observe a committed filter update before migrating shared state."""
import json
import threading
from pathlib import Path

import pytest

from memorive.sessions.controller import SessionsProductController
from memorive.sessions.controller import product_controller


class Service:
    def call(self, method, params):
        return {}


@pytest.mark.parametrize("target", ["projection", "settings"])
def test_late_constructor_preserves_a_committed_update(tmp_path, monkeypatch, target):
    roots = {"codex_home":tmp_path / "synthetic-a","claude_home":tmp_path / "synthetic-b"}
    def build():
        return SessionsProductController(Service(),object(),tmp_path / "contracts",tmp_path / "fixtures",
                                         tmp_path / "state",source_roots=roots)
    first = build()
    first.call("sessions.list", {"limit_per_source":20,"search":"earlier"})
    if target == "settings":
        first._refinement_settings_path.unlink()
    guard = first._state_lock
    ready, committed = threading.Event(), threading.Event()
    failures = []
    # The old constructor reads a pre-migration image without the shared lock.
    # A synchronized constructor instead announces that it is waiting for the writer.
    original_read = Path.read_text
    def controlled_read(path,*args,**kwargs):
        data=original_read(path,*args,**kwargs)
        if target=="projection" and path==first.state_path and threading.current_thread() is builder and not ready.is_set():
            ready.set()
            assert committed.wait(5)
        return data
    original_exists = Path.exists
    def controlled_exists(path):
        exists=original_exists(path)
        if (target=="settings" and path==first._refinement_settings_path
                and threading.current_thread() is builder and not ready.is_set()):
            ready.set()
            assert committed.wait(5)
        return exists
    class ObservedGuard:
        def __enter__(self):
            ready.set()
            guard.acquire()
            return self
        def __exit__(self,*args):
            guard.release()
    monkeypatch.setattr(Path,"read_text",controlled_read)
    monkeypatch.setattr(Path,"exists",controlled_exists)
    monkeypatch.setattr(product_controller,"_projection_state_lock",lambda path:ObservedGuard())
    def construct():
        try:
            later=build()
            later.session_archive.close()
        except BaseException as exc:
            failures.append(exc)
    builder=threading.Thread(target=construct)
    try:
        with guard:
            builder.start()
            assert ready.wait(5)
            if target=="projection":
                first.call("sessions.list",{"limit_per_source":50,"search":"updated"})
                chosen=first.state_path
            else:
                first.call("sessions.refinement_settings_save", {"profile_ref":"","include_tasks":False,"include_risks":False})
                chosen=first._refinement_settings_path
            expected=json.loads(chosen.read_text(encoding="utf8"))
            committed.set()
        builder.join(8)
        assert not builder.is_alive() and not failures
        actual=json.loads(chosen.read_text(encoding="utf8"))
        assert actual==expected
    finally:
        committed.set()
        builder.join(8)
        first.session_archive.close()
