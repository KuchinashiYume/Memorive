"""Which of its icons the running window shows (product/desktop/main_window.py): the one for a light or a dark taskbar."""
from __future__ import annotations

from contextlib import nullcontext
import os
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
for folder in (ROOT / "product" / "desktop", ROOT / "source"):
    sys.path.insert(0, str(folder))

pytestmark = pytest.mark.skipif(os.name != "nt", reason="the Windows registry")


@pytest.mark.parametrize("value, light", [(1, True), (0, False), (None, False)])
def test_the_taskbar_is_dark_unless_windows_says_light(monkeypatch: pytest.MonkeyPatch, value: int | None, light: bool) -> None:
    import winreg
    from main_window import taskbar_is_light

    def read(_key: object, name: str) -> tuple[int, int]:
        if name != "SystemUsesLightTheme" or value is None:  # programs have a value of their own, AppsUseLightTheme
            raise FileNotFoundError(name)
        return value, winreg.REG_DWORD

    monkeypatch.setattr(winreg, "OpenKey", lambda *_where: nullcontext())
    monkeypatch.setattr(winreg, "QueryValueEx", read)
    assert taskbar_is_light() is light
