"""The small window of a move: what it is doing, and the buttons to cancel or to go back."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from pathlib import Path
import threading
import time
from typing import Any

from data_move import texts
from data_move.run import Move
from product_identity import BRAND

_SCRIPT = """
const dialog = document.getElementById('desktop-close-dialog');
const notice = document.getElementById('desktop-close-notice');
const folders = notice.cloneNode(false);
folders.removeAttribute('id');
notice.after(folders);
const actions = dialog.querySelector('.desktop-close-actions');
function call(name, ...values) { return window.pywebview.api[name](...values); }
function press(action) { if (action) call(action); }
let shown = '';
async function look() {
  const view = await call('view');
  const now = JSON.stringify(view);
  if (now !== shown) {
    shown = now;
    notice.textContent = view.notice;
    folders.textContent = view.folders;
    dialog.querySelector('[data-window-action="x"]').hidden = !view.buttons.length;
    actions.replaceChildren(...view.buttons.map(button => {
      const element = document.createElement('button');
      element.type = 'button';
      element.className = 'desktop-close-button';
      element.textContent = button.label;
      element.addEventListener('click', () => press(button.action));
      return element;
    }));
    const box = dialog.getBoundingClientRect();
    call('fit', Math.ceil(box.width), Math.ceil(box.height));
  }
  setTimeout(look, 400);
}
dialog.querySelector('[data-window-action="x"]').addEventListener('click', () => press(JSON.parse(shown || '{"buttons":[]}').buttons[0]?.action));
dialog.addEventListener('cancel', event => event.preventDefault());
dialog.showModal();
if (window.pywebview && window.pywebview.api) look();
else window.addEventListener('pywebviewready', look, {once: true});
"""


class _Api:
    """What the page asks for."""

    def __init__(self, move: Move, language: str):
        self._move = move
        self._language = language
        self._window: Any = None

    def view(self) -> dict[str, Any]:
        return texts.view(self._move.state(), self._language)

    def cancel(self) -> None:
        self._move.cancel()

    def go_back(self) -> None:
        self._move.go_back()

    def close(self) -> None:
        self._window.destroy()

    def fit(self, width: int, height: int) -> None:
        from startup_notice import _MARGIN, _center
        self._window.resize(int(width) + 2 * _MARGIN, int(height) + 2 * _MARGIN)
        _center(self._window.native)
        self._window.show()


def show(move: Move, asked: dict[str, Any]) -> int:
    """Make the move while its window is shown. Without a window the move is made all the same."""
    made = threading.Thread(target=move.run, name="memorive-data-move", daemon=True)
    language = asked.get("language") if asked.get("language") in texts.TITLE else "zh-CN"
    try:
        _window(move, made, language, int(asked.get("font_scale_percent") or 100))
    except Exception:
        if not made.ident:
            made.start()
    if made.ident:
        made.join()
    return 0


def _window(move: Move, made: threading.Thread, language: str, percent: int) -> None:
    import webview

    from app_files import resource_root
    from data_move.run import environment
    from startup_notice import dialog_page

    scratch = Path(environment(move.program)["TEMP"])
    page = scratch / "data-move.html"
    page.write_text(dialog_page(resource_root() / "bundle_integrated.html", language, percent, title=texts.TITLE[language], notice="",
                                leave=texts.view(move.state(), language)["buttons"][0]["label"], actions="", script=_SCRIPT), encoding="utf-8")
    api = _Api(move, language)
    window = webview.create_window(
        BRAND, url=str(page.resolve()), js_api=api, width=1280, height=960, resizable=False, frameless=True, easy_drag=True,
        shadow=True, focus=True, text_select=False, zoomable=False, background_color="#F7F5F1", hidden=True)
    api._window = window

    def make() -> None:
        made.start()
        made.join()
        if texts.view(move.state(), language)["over"]:
            time.sleep(1)  # long enough to read it
            window.destroy()

    webview.start(make, gui="edgechromium", debug=False, http_server=False, private_mode=True, storage_path=str(scratch / "webview"))


def say_maintenance(program: Path) -> int:
    """The program was started while its data is being moved, or an update is made: show the move's window."""
    from data_move import record
    try:
        move = record.move_under_way(program)
    except ValueError:
        move = None
    if not (move and move.get("pid") and _to_front(int(move["pid"]))):
        from startup_notice import _native_message
        language = (move or {}).get("language")
        _native_message(BRAND, texts.MAINTENANCE.get(language) or chr(10).join(texts.MAINTENANCE.values()))
    return 3


def _to_front(pid: int) -> bool:
    user = ctypes.WinDLL("user32", use_last_error=True)
    found: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def look(handle, _):
        owner = wintypes.DWORD()
        user.GetWindowThreadProcessId(handle, ctypes.byref(owner))
        if owner.value == pid and user.IsWindowVisible(handle):
            found.append(handle)
        return True

    user.EnumWindows(look, 0)
    for handle in found:
        user.SetForegroundWindow(handle)
    return bool(found)
