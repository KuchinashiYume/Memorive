"""The desk assistant's menu, its clicks and its drags, with the real Windows controls; the window is never shown."""
from __future__ import annotations

import os
from pathlib import Path
import sys
import threading
from types import SimpleNamespace
from typing import Any, Callable

import pytest

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows Forms")
pytest.importorskip("clr")

ROOT = Path(__file__).resolve().parents[1]
for folder in (ROOT / "product" / "desktop", ROOT / "source"):
    sys.path.insert(0, str(folder))

from memorive.desktop.assistant.desktop import AssistantDesktop  # noqa: E402


class Api:
    """What the window calls, over the real reading and opening of shortcuts."""

    def __init__(self, shortcuts: list[dict[str, str]]) -> None:
        self.shortcuts = shortcuts
        self.desktop = object.__new__(AssistantDesktop)
        self.actions: list[str] = []
        self.moves: list[dict[str, Any]] = []
        self.receipts: list[dict[str, Any]] = []
        self.claims: list[dict[str, Any]] = []
        self.language: str | None = "zh-CN"

    def _current_preferences(self) -> dict[str, Any]:
        if self.language is None:
            raise RuntimeError("the service is not there")
        return {"language": self.language}

    def assistant_shortcut_entries(self) -> list[dict[str, str]]:
        return self.shortcuts

    def assistant_target_status(self, request: dict[str, Any]) -> dict[str, Any]:
        return self.desktop.target_status(request)

    def assistant_launch_target(self, request: dict[str, Any]) -> dict[str, Any]:
        return self.desktop.launch_target(request)

    def assistant_shortcut(self, request: dict[str, Any]) -> dict[str, Any]:
        self.actions.append(request["action_id"])
        return {"status": "PASS", "main_window_focus": {"status": "PASS"}}

    def assistant_move_window(self, request: dict[str, Any]) -> None:
        self.moves.append(request)

    def expression_pack_for_assistant(self) -> dict[str, Any]:
        return {"root": "", "looks": {"idle": [{"text": "(^_^)"}]}}

    def attach_expression_pack_listener(self, listener: Callable[[], None]) -> None:
        self.reload = listener

    def claim_assistant_presentation_delivery(self, request: dict[str, Any]) -> dict[str, Any]:
        self.claims.append(request)
        if request["delivery_id"] == "unreadable":
            raise OSError("no store")
        return {"status": "CLAIMED", "already_consumed": request["delivery_id"] == "shown before"}

    def record_assistant_presentation_receipt(self, receipt: dict[str, Any]) -> None:
        self.receipts.append(receipt)


class AtOnce:
    """threading for the actions: their thread runs at once, in this one."""

    @staticmethod
    def Thread(target: Callable[[], None], daemon: bool) -> Any:
        return SimpleNamespace(start=target)


@pytest.fixture
def with_pet(monkeypatch: pytest.MonkeyPatch) -> Callable[..., None]:
    """Run a function with a window of its own, on a thread of the kind Windows Forms wants."""
    from System.Threading import ApartmentState, Thread, ThreadStart
    from desk_assistant import actions
    from desk_assistant.window import PetWindow
    monkeypatch.setattr(actions, "threading", AtOnce)

    def run(work: Callable[[PetWindow, Api], None], *shortcuts: dict[str, str]) -> None:
        errors: list[BaseException] = []

        def inside() -> None:
            try:
                api = Api(list(shortcuts))
                pet = PetWindow(api)
                try:
                    assert pet.move(300, 300, 90, 90) == (300, 300, 90, 90)
                    work(pet, api)
                finally:
                    pet.form.Dispose()
            except BaseException as error:  # handed to the test's thread
                errors.append(error)

        thread = Thread(ThreadStart(inside))
        thread.SetApartmentState(ApartmentState.STA)
        thread.Start()
        thread.Join()
        if errors:
            raise errors[0]

    return run


def press(pet, button: str = "Left"):
    from System.Windows.Forms import MouseButtons
    return None, SimpleNamespace(Button=getattr(MouseButtons, button))


def items(pet) -> list[tuple[str, bool]]:
    return [(str(item.Text), bool(item.Enabled)) for item in pet.menu.strip.Items if item.Available and str(item.Text)]


def test_the_menu_shows_a_program_a_folder_and_a_web_page_and_opens_them(with_pet, monkeypatch, tmp_path: Path) -> None:
    program = tmp_path / "editor.exe"
    program.write_bytes(b"")
    started, opened, pages = [], [], []
    desktop = sys.modules["memorive.desktop.assistant.desktop"]
    monkeypatch.setattr(desktop.subprocess, "Popen", lambda command, **_: started.append(command) or SimpleNamespace(pid=1))
    monkeypatch.setattr(desktop.os, "startfile", opened.append)
    monkeypatch.setattr(desktop.webbrowser, "open", lambda url, new: pages.append(url) or True)

    def work(pet, api) -> None:
        pet.menu.refresh()
        assert items(pet) == [("打开 Memorive", True), ("编辑器", True), ("论文", True), ("GPT网站", True),
                              ("桌面助手设置", True), ("暂时隐藏", True)]
        for item in list(pet.menu.strip.Items):
            if str(item.Text) in {"编辑器", "论文", "GPT网站"}:
                item.PerformClick()
                assert pet.actions.last_status == "LAUNCHED"

    with_pet(work, {"name": "编辑器", "target": str(program)}, {"name": "论文", "target": str(tmp_path)},
             {"name": "GPT网站", "target": "https://chatgpt.com/?a=1"})
    assert started == [[str(program)]]
    assert opened == [str(tmp_path)]
    assert pages == ["https://chatgpt.com/?a=1"]  # the default browser


def test_a_place_that_is_gone_is_greyed_out_and_an_empty_slot_is_not_shown(with_pet, tmp_path: Path) -> None:
    def work(pet, api) -> None:
        pet.menu.refresh()
        assert items(pet)[1:-2] == [("论文", False)]
        api.shortcuts = [{"name": "", "target": ""}] * 3
        pet.menu.refresh()
        assert items(pet) == [("打开 Memorive", True), ("桌面助手设置", True), ("暂时隐藏", True)]

    with_pet(work, {"name": "论文", "target": str(tmp_path / "gone")}, {"name": "", "target": ""}, {"name": "", "target": ""})


def test_the_menu_speaks_the_language_of_the_settings(with_pet, tmp_path: Path) -> None:
    def work(pet, api) -> None:
        for language, words in (("en-US", ["Open Memorive", "Desktop assistant settings", "Hide for now"]),
                                ("ja-JP", ["Memorive を開く", "デスクトップアシスタントの設定", "一時的に隠す"]),
                                (None, ["Memorive を開く", "デスクトップアシスタントの設定", "一時的に隠す"]),
                                ("zh-CN", ["打开 Memorive", "桌面助手设置", "暂时隐藏"])):
            api.language = language
            pet.menu.refresh()
            assert [text for text, _ in items(pet) if text != "论文"] == words
        api.language = "en-US"
        pet.menu.refresh()
        assert "This place is not available" in [str(item.ToolTipText) for item in pet.menu.strip.Items]

    with_pet(work, {"name": "论文", "target": str(tmp_path / "gone")})


def test_the_menu_opens_memorive_its_settings_and_hides(with_pet) -> None:
    def work(pet, api) -> None:
        for item in list(pet.menu.strip.Items):
            if str(item.Text):
                item.PerformClick()
        assert api.actions == ["OPEN_Desktop_MAIN", "OPEN_DESKTOP_ASSISTANT_SETTINGS", "HIDE_DESKTOP_ASSISTANT"]

    with_pet(work)


def test_a_click_opens_memorive_and_a_drag_moves_and_keeps_the_place(with_pet, monkeypatch) -> None:
    from desk_assistant import window
    pointer = SimpleNamespace(X=120, Y=180)
    monkeypatch.setattr(window, "Cursor", SimpleNamespace(Position=pointer))

    def work(pet, api) -> None:
        pet.on_mouse_down(*press(pet))
        pet.on_mouse_up(*press(pet))
        assert api.actions == ["OPEN_Desktop_MAIN"] and pet.player.motion == "INTERACTION" and api.moves == []

        pet.on_mouse_down(*press(pet))
        assert pet.picture.Capture  # moves come to the window even when the pointer is faster than it
        pointer.X += 40
        pointer.Y += 25
        pet.on_drag_tick(None, None)
        assert (pet.form.Left, pet.form.Top) == (340, 325) and pet.player.frame == "drag"
        pet.on_mouse_up(*press(pet))
        assert api.moves == [{"x": 340, "y": 325, "persist": True}] and len(api.actions) == 1
        assert pet.player.frame == "idle" and not pet.picture.Capture

    with_pet(work)


def test_it_is_a_borderless_window_above_the_others_and_not_in_the_taskbar(with_pet) -> None:
    def work(pet, api) -> None:
        assert str(pet.form.FormBorderStyle) == "None" and pet.form.TopMost and not pet.form.ShowInTaskbar
        assert pet.form.AllowTransparency and pet.surface.updates > 0  # drawn with soft edges, not cut out by a colour
        assert not pet.visible  # whoever starts it decides that

    with_pet(work)


def test_it_is_placed_at_the_size_of_its_monitor(with_pet) -> None:
    def work(pet, api) -> None:
        assert pet.move(-200, 40, 135, 135) == (-200, 40, 135, 135)
        assert (pet.form.ClientSize.Width, pet.picture.Width) == (135, 135)

    with_pet(work)


def test_closing_it_hides_it_and_the_end_of_the_program_closes_it(with_pet) -> None:
    def work(pet, api) -> None:
        pet.form.Close()  # Alt+F4
        assert not pet.form.IsDisposed and api.actions == ["HIDE_DESKTOP_ASSISTANT"]
        pet.destroy()
        assert pet.form.IsDisposed

    with_pet(work)


def test_a_drag_that_loses_the_mouse_ends_where_it_is(with_pet, monkeypatch) -> None:
    from desk_assistant import window
    # The window reads the pointer on press, on each tick and when the capture is lost; held still here, so a mouse
    # moved on the machine while the test runs cannot shift where the drag ends.
    monkeypatch.setattr(window, "Cursor", SimpleNamespace(Position=SimpleNamespace(X=120, Y=180)))

    def work(pet, api) -> None:
        pet.on_mouse_down(*press(pet))
        pet.drag.cursor_x -= 40
        pet.on_drag_tick(None, None)
        pet.picture.Capture = False
        assert pet.drag is None and api.actions == [] and api.moves[0]["x"] == 340

    with_pet(work)


def test_a_right_button_is_not_a_click(with_pet) -> None:
    def work(pet, api) -> None:
        pet.on_mouse_down(*press(pet, "Right"))
        pet.on_mouse_up(*press(pet, "Right"))
        assert pet.drag is None and api.actions == []

    with_pet(work)


def test_what_must_show_once_is_claimed_first_and_written_down(with_pet) -> None:
    from desk_assistant.presenter import Presenter

    def work(pet, api) -> None:
        presenter = Presenter(api, pet)
        job = {"animation_state": "ERROR", "reason_code": "R", "locator": "memorive://job/1", "reduced_motion": False}
        assert presenter({**job, "delivery_id": "shown before"})["deduplicated"]
        assert presenter({**job, "delivery_id": "unreadable"})["durable_claim_status"] == "BLOCKED:OSError"
        assert not pet.player.playing
        assert presenter({**job, "delivery_id": "new"})["single_shot_started"]
        assert [receipt["event"] for receipt in api.receipts] == ["DEDUPLICATED", "DEDUPLICATED", "STARTED"]
        assert all(claim["animation_state"] == "ERROR" for claim in api.claims)

    with_pet(work)


def test_the_receipts_are_written_in_order_and_off_this_thread() -> None:
    from desk_assistant.presenter import Receipts
    seen = []

    def write(receipt: dict[str, Any]) -> None:
        seen.append((receipt["n"], threading.current_thread().name))
        if receipt["n"] == 1:
            raise OSError("disk full")

    receipts = Receipts(write)
    for n in range(3):
        receipts.add({"n": n})
    receipts.wait()
    receipts.close()
    assert [n for n, _thread in seen] == [0, 1, 2] and receipts.errors == 1
    assert threading.current_thread().name not in {thread for _n, thread in seen}


def test_another_pack_in_settings_changes_the_face_that_shows(with_pet) -> None:
    def work(pet, api) -> None:
        api.expression_pack_for_assistant = lambda: {"root": "", "looks": {"idle": [{"text": "\\(^o^)/"}]}}
        pet.reload_faces()
        assert pet.faces.text(pet.player.frame) == "\\(^o^)/"

    with_pet(work)


def test_the_program_is_asked_every_few_seconds_also_after_it_failed(monkeypatch: pytest.MonkeyPatch) -> None:
    from desk_assistant import start
    monkeypatch.setattr(start, "REFRESH_SECONDS", 0.01)
    asked, again = [], threading.Event()

    def bootstrap(request: dict[str, Any]) -> dict[str, Any]:
        asked.append(request)
        if len(asked) == 1:
            raise ConnectionError("the service is starting")
        if len(asked) == 4:
            again.set()
        return {"native_presentation_status": "APPLIED"}

    refresh = start.Refresh(SimpleNamespace(assistant_bootstrap=bootstrap))
    refresh.start()
    assert again.wait(5)
    refresh.stop()
    assert asked[:4] == [{}] * 4


def test_the_refresh_can_be_paused(monkeypatch: pytest.MonkeyPatch) -> None:
    from desk_assistant import start
    monkeypatch.setattr(start, "REFRESH_SECONDS", 0.01)
    asked = []
    refresh = start.Refresh(SimpleNamespace(assistant_bootstrap=lambda request: asked.append(request) or {"native_presentation_status": "APPLIED"}))
    refresh.enabled = False
    refresh.start()
    assert not threading.Event().wait(0.1) and asked == []
    refresh.enabled = True
    assert not threading.Event().wait(0.2) and asked
    refresh.stop()
