"""Settings preflight reads free space from the volume selected by the user."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import shutil

import pytest

from test_settings_save_checks import controller


@pytest.mark.parametrize("delta", [-1, 0, 17])
def test_changed_workspace_uses_its_volume_capacity(controller, tmp_path, monkeypatch, delta):
    settings = deepcopy(controller.store.load()["settings"])
    folder = tmp_path / "new-workspace"
    folder.mkdir()
    settings["directories"]["workspace_root"] = str(folder)
    minimum = controller.directory_policy.minimum_free_bytes
    calls = []
    def usage(path):
        calls.append(Path(path).name)
        return SimpleNamespace(free=minimum + (delta if Path(path).name == folder.name else 123))
    monkeypatch.setattr(shutil, "disk_usage", usage)
    receipt = controller.preview(settings)
    selected = next(row for row in receipt["directory_preflight"]["roles"] if row["role"] == "workspace_root")
    assert selected["free_bytes"] == minimum + delta
    assert calls.count(folder.name) == 1
    assert selected["reason"] == ("DISK_SPACE_INSUFFICIENT" if delta < 0 else "NONE")
    assert receipt["status"] == ("BLOCKED" if delta < 0 else "PASS")


@pytest.mark.parametrize(("error", "reason"), [(FileNotFoundError, "DIRECTORY_MISSING"), (PermissionError, "DIRECTORY_NOT_WRITABLE")])
def test_changed_volume_disappears_or_denies_probe(controller, tmp_path, monkeypatch, error, reason):
    settings = deepcopy(controller.store.load()["settings"])
    folder = tmp_path / "removable"
    folder.mkdir()
    settings["directories"]["workspace_root"] = str(folder)
    def usage(path):
        if Path(path).name == folder.name:
            raise error()
        return SimpleNamespace(free=100_000_000)
    monkeypatch.setattr(shutil, "disk_usage", usage)
    preview = controller.preview(settings)
    assert preview["status"] == "BLOCKED" and preview["errors"] == [reason]
