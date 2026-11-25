"""The window's side of the updates (product/desktop/update_service.py), without the update helper."""
from __future__ import annotations

from types import SimpleNamespace

from update_service import UpdateService


def test_an_update_of_a_program_that_was_uninstalled_does_not_stop_the_checks(tmp_path, monkeypatch):
    """The record in the data names the update; the records of the program it was made by are put aside by Setup, and
    the program that was installed over the data has none yet."""
    program, asked = tmp_path / "Memorive", []
    service = UpdateService(SimpleNamespace(_state_dir=tmp_path / "Data/state", _data_moving=False))
    service.record["operation_id"] = "update-of-the-earlier-program"
    monkeypatch.setattr(service, "_context", lambda: (None, program, None, None, False))

    def helper(action, **values):
        asked.append(action)
        if action == "bind":
            (program / "updates").mkdir(parents=True)
            (program / "updates/binding.json").write_text("{}", encoding="utf-8")
        elif not (program / "updates/binding.json").exists():
            raise RuntimeError("UPDATE_HELPER_FAILED")
        if action == "release-orphan":
            assert values == {"operation": "update-of-the-earlier-program"}
            return {"record": {**service.record, "operation_id": None}}
        return {"state": "IDLE"}

    monkeypatch.setattr(service, "_execute", helper)
    service.call("updates.check", {"automatic": True})
    service.future.join(30)
    assert asked == ["bind", "release-orphan", "check"]
    assert service.record["operation_id"] is None and service.error is None
