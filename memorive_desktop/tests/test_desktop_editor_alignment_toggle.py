from __future__ import annotations

import os
from pathlib import Path

import pytest

from memorive.desktop.api import ProductApi
from memorive.desktop.assistant.desktop import AssistantDesktop
from memorive.desktop.assistant.models import AssistantWindowPlacement
from memorive.desktop.assistant.placement import WorkArea, clamp_placement


ATTEMPT_ROOT = Path(__file__).resolve().parents[1]


class _Window:
    """The desk assistant's window (product/desktop/desk_assistant/window.py): where it was told to go."""

    def __init__(self, wrong_size: bool = False) -> None:
        self.places: list[tuple[int, int, int, int]] = []
        self.wrong_size = wrong_size

    def move(self, x: int, y: int, width: int, height: int) -> tuple[int, int, int, int]:
        self.places.append((x, y, width, height))
        return (x, y, width + 1, height) if self.wrong_size else (x, y, width, height)


def _placed(tmp_path: Path, monkeypatch, window: _Window):
    """The desk assistant on two monitors, the second with a smaller scale."""
    areas = (WorkArea("DISPLAY1", 0, 0, 2880, 1560, primary=True, dpi_percent=150),
             WorkArea("DISPLAY2", 2880, 0, 4800, 1040, dpi_percent=100))
    api = ProductApi(tmp_path / "state", ATTEMPT_ROOT / "source", ATTEMPT_ROOT / "source" / "facade_method_binding.json",
                     session_source_roots={"codex_home": tmp_path / "codex", "claude_home": tmp_path / "claude"})
    monkeypatch.setattr(api._desk_assistant, "_detect_work_areas", lambda kind: areas)
    api._desk_assistant.areas = areas
    api.attach_assistant_window(window)
    return api


def test_it_takes_the_scale_of_the_monitor_it_is_dragged_to_and_comes_back_there(tmp_path: Path, monkeypatch) -> None:
    window = _Window()
    api = _placed(tmp_path, monkeypatch, window)
    try:
        api.assistant_move_window({"x": 300, "y": 400, "persist": False})
        assert window.places[-1] == (300, 400, 155, 155)  # 90 at 150 %, drawn at 115 %
        api.assistant_move_window({"x": 3000, "y": 200, "persist": True})
        assert window.places[-1] == (3000, 200, 104, 104)
        kept = api.assistant_initial_placement()
        assert (kept["monitor_id"], kept["x"], kept["y"], kept["dpi_percent"]) == ("DISPLAY2", 3000, 200, 100)
        api.assistant_move_window({"x": 9000, "y": 9000, "persist": False})
        assert window.places[-1] == (4800 - 104, 1040 - 104, 104, 104)  # never off the screen
    finally:
        api.close()


def test_a_window_that_did_not_take_its_place_is_an_error(tmp_path: Path, monkeypatch) -> None:
    api = _placed(tmp_path, monkeypatch, _Window(wrong_size=True))
    try:
        with pytest.raises(RuntimeError, match="ASSISTANT_NATIVE_SIZE_MISMATCH"):
            api.assistant_move_window({"x": 300, "y": 400, "persist": False})
    finally:
        api.close()


@pytest.mark.skipif(os.name != "nt", reason="the monitors of Windows")
@pytest.mark.filterwarnings("error::pytest.PytestUnraisableExceptionWarning")
def test_the_monitors_of_this_computer_are_found() -> None:
    areas = AssistantDesktop._detect_work_areas(WorkArea)
    assert sum(area.primary for area in areas) == 1
    assert len({area.monitor_id for area in areas}) == len(areas)
    assert all(area.right > area.left and area.bottom > area.top and 50 <= area.dpi_percent <= 500 for area in areas)
