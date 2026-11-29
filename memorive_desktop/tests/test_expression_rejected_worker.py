"""A local preview that cannot start leaves the console usable and closable."""
import threading
import pytest
from memorive.desktop.test_console.expressions import ExpressionController


def test_rejected_preview_is_not_accepted_and_the_session_can_retry(monkeypatch):
    shown = threading.Event()
    class Renderer:
        def begin(self, event, stop):
            shown.set()
            return event
        def observe(self, lease):
            return {"visible":True}
        def end(self, lease):
            return True
    console = ExpressionController("synthetic",threading.Event())
    console.bind(Renderer())
    params = {"event_id":"frame.idle","duration_ms":5000}
    before = console.state()
    def reject(thread):
        raise RuntimeError("synthetic start rejected")
    with monkeypatch.context() as patch:
        patch.setattr(threading.Thread, "start", reject)
        with pytest.raises(RuntimeError,match="synthetic start rejected"):
            console.trigger(params,"rejected")
    assert console.state() == before and console.close()
    assert console.trigger(params,"retry")["probe"]["state"] == "ACCEPTED"
    try:
        assert shown.wait(3)
    finally:
        console.close()
    last = console.state()
    assert last["active"] is None and last["history"][-1]["restored"]
    assert last["history"][-1]["state"] == "CANCELLED"
