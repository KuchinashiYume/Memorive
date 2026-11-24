"""The main window's place while the data is being moved: what the move is doing, and the buttons to cancel or go back.

The program itself is closed then. This is a window of the same size in the same place, with one page in it.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import html
from pathlib import Path
import subprocess
import sys
import threading
import time
from typing import Any, Callable

from data_move import record, run, texts
from data_move.run import Move, environment
from product_identity import BRAND

_STYLE = """<style>
body { margin:0; height:100vh; overflow:auto; background:#F7F5F1; }
#data-move { box-sizing:border-box; display:flex; flex-direction:column; justify-content:center; gap:18px; width:min(640px, calc(100vw - 96px));
  min-height:100vh; margin:0 auto; padding:48px 0; }
#data-move > * { margin:0; }
#data-move-track { height:6px; overflow:hidden; border-radius:999px; background:#E8E3DA; }
#data-move-track > span { display:block; width:0; height:100%; background:#8F5334; }
</style>
"""
_SCRIPT = """
const part = name => document.getElementById('data-move-' + name);
const call = (name, ...values) => window.pywebview.api[name](...values);
let shown = '';
async function look() {
  const view = await call('view');
  const now = JSON.stringify(view);
  if (now !== shown) {
    shown = now;
    part('notice').textContent = view.notice;
    part('folders').textContent = view.folders;
    part('track').hidden = view.percent === null;
    part('track').firstElementChild.style.width = `${view.percent || 0}%`;
    part('actions').replaceChildren(...view.buttons.map(button => {
      const element = document.createElement('button');
      element.type = 'button';
      element.className = 'desktop-close-button';
      element.textContent = button.label;
      element.addEventListener('click', () => call('press', button.action));
      return element;
    }));
  }
  setTimeout(look, 400);
}
if (window.pywebview && window.pywebview.api) look();
else window.addEventListener('pywebviewready', look, {once: true});
"""


class _Api:
    """What the page asks for."""

    def __init__(self, look: Callable[[], dict[str, Any]], actions: dict[str, Callable[[], None]]):
        self._look = look
        self._actions = actions

    def view(self) -> dict[str, Any]:
        return self._look()

    def press(self, action: str) -> None:
        if action in [button["action"] for button in self._look()["buttons"]]:
            self._actions[action]()


def show(move: Move, asked: dict[str, Any]) -> int:
    """Make the move while its window is shown. Without a window the move is made all the same."""
    made = threading.Thread(target=move.run, name="memorive-data-move", daemon=True)
    language = _language(asked)

    def work(window: Any) -> None:
        made.start()
        made.join()
        if move.state()["phase"] in texts.OVER:
            time.sleep(1)  # long enough to read it
            window.destroy()

    try:
        _open(move.program, asked, lambda: texts.view(move.state(), language), {"cancel": move.cancel, "go_back": move.go_back}, work,
              lambda: closing(move))
    except Exception:
        if not made.ident:
            made.start()
    if made.ident:
        made.join()
    return 0


def closing(move: Move) -> bool:
    """Whether the window may close. Until the move is over, closing it cancels what can be cancelled; nothing stops
    half-way."""
    phase = move.state()["phase"]
    if phase in texts.CANCELLABLE:
        move.cancel()
    return phase in (*texts.OVER, run.FAILED)


def wait_for_maintenance(program: Path) -> int:
    """The program was started while its data is moved or an update is made. A move has its window already; otherwise
    this one waits, and starts the program when that is done."""
    try:
        asked = record.move_under_way(program) or {}
    except ValueError:
        asked = {}
    if asked.get("pid") and _to_front(int(asked["pid"])):
        return 3
    language = _language(asked)

    def work(window: Any) -> None:
        from update_startup import acquire
        while window.native is not None and not window.native.IsDisposed:
            try:
                acquire()
            except RuntimeError as error:
                if str(error) != "UPDATE_MAINTENANCE_IN_PROGRESS":
                    break
                time.sleep(1)
            else:
                break
        else:
            return
        subprocess.Popen([sys.executable], close_fds=True)
        window.destroy()

    _open(program, asked, lambda: {"notice": texts.MAINTENANCE[language], "folders": "", "percent": None, "buttons": []}, {}, work, lambda: True)
    return 3


def _language(asked: dict[str, Any]) -> str:
    return asked.get("language") if asked.get("language") in texts.TITLE else "zh-CN"


def _open(program: Path, asked: dict[str, Any], look: Callable[[], dict[str, Any]], actions: dict[str, Callable[[], None]],
          work: Callable[[Any], None], may_close: Callable[[], bool]) -> None:
    import webview

    from app_files import resource_root
    from startup_notice import app_page

    language, scratch = _language(asked), Path(environment(program)["TEMP"])
    page = scratch / "data-move.html"
    page.write_text(app_page(
        resource_root() / "bundle_integrated.html", language, int(asked.get("font_scale_percent") or 100),
        _STYLE + f'<main id="data-move" data-desktop-no-translate="true"><h2>{html.escape(texts.TITLE[language])}</h2>'
        '<p id="data-move-notice" role="status"></p><div id="data-move-track" hidden><span></span></div>'
        '<p id="data-move-folders"></p><div id="data-move-actions"></div></main>\n', _SCRIPT), encoding="utf-8")
    window = webview.create_window(
        BRAND, url=str(page.resolve()), js_api=_Api(look, {**actions, "close": lambda: window.destroy()}), width=1440, height=900,
        resizable=True, hidden=False, focus=True, text_select=True, zoomable=False, background_color="#F7F5F1")

    window.events.before_show += lambda: place(int(window.native.Handle.ToInt64()), asked.get("placement"))
    window.events.closing += may_close
    webview.start(work, window, gui="edgechromium", debug=False, http_server=False, private_mode=True, storage_path=str(scratch / "webview"))


# ── the place of the main window ──

class _Placement(ctypes.Structure):
    _fields_ = [("length", wintypes.UINT), ("flags", wintypes.UINT), ("show", wintypes.UINT), ("minimized", wintypes.POINT),
                ("maximized", wintypes.POINT), ("normal", wintypes.RECT)]


def placement(handle: int) -> list[int]:
    """Where a window is: whether it is maximized, and its place when it is not."""
    found = _Placement(length=ctypes.sizeof(_Placement))
    ctypes.WinDLL("user32").GetWindowPlacement(wintypes.HWND(handle), ctypes.byref(found))
    normal = found.normal
    return [int(found.show == 3), normal.left, normal.top, normal.right, normal.bottom]


def place(handle: int, wanted: list[int] | None) -> None:
    if wanted:
        maximized, *normal = wanted
        ctypes.WinDLL("user32").SetWindowPlacement(wintypes.HWND(handle), ctypes.byref(_Placement(
            length=ctypes.sizeof(_Placement), show=3 if maximized else 1, normal=wintypes.RECT(*normal))))


def _to_front(pid: int) -> bool:
    user = ctypes.WinDLL("user32", use_last_error=True)
    found: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def look(handle, _):
        owner = wintypes.DWORD()
        user.GetWindowThreadProcessId(wintypes.HWND(handle), ctypes.byref(owner))
        if owner.value == pid and user.IsWindowVisible(wintypes.HWND(handle)):
            found.append(handle)
        return True

    user.EnumWindows(look, 0)
    for handle in found:
        user.SetForegroundWindow(wintypes.HWND(handle))
    return bool(found)
