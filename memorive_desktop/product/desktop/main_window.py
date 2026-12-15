"""The main window: creating it, and what it is as a Windows window: its icon and the tray's, the tray menu, Windows
notifications, what closing does, and files that must not replace the page.
"""
from __future__ import annotations

import json
import sys
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any

from app_files import resource_root
from product_identity import BRAND

if TYPE_CHECKING:
    import webview
    from memorive.desktop.api import ProductApi

_MAIN_WINDOW_BEHAVIORS: dict[int, dict[str, Any]] = {}


def create_main_window(api: ProductApi, page: Path, *, on_top: bool) -> webview.Window:
    import webview
    from window_chrome import MainWindowChrome

    # Serve the immutable local bundle and citation links through one loopback-only
    # resource server. WebView2 NavigateToString has a 2 MiB ceiling; the
    # bundled PDF renderer intentionally makes the integrated document larger.
    # 960 x 640 is the narrowest window the page checks cover; smaller windows are not supported.
    from socketserver import ThreadingMixIn
    from wsgiref.simple_server import make_server, WSGIServer, WSGIRequestHandler
    from bottle import Bottle, HTTPResponse, request, static_file
    from memorive.research.workspace.evidence_links import PORT_FILE, WINDOW_PORT, event_prefix

    workspace = api._profile_path("WORKSPACE") / "research_workspace"
    workspace.mkdir(parents=True, exist_ok=True)
    packaged = getattr(sys, 'frozen', False)
    port_file = workspace / (WINDOW_PORT if packaged else PORT_FILE)
    app = Bottle()

    @app.get("/")
    def main_page():
        return static_file(page.name, root=page.parent)

    @app.get("/assets/<name:path>")
    def assets(name):
        return static_file(name, root=page.parent / "assets")

    @app.get("/evidence")
    def open_citation():
        # Link previews and embedded resources must not navigate the user's window.
        if request.method == "GET" and request.headers.get("Sec-Fetch-Dest") == "document" and not request.headers.get("Sec-Purpose"):
            args = {key: request.query.get(key) for key in ("project", "evidence_id", "expected_hash")}
            if not all(args.values()):
                return HTTPResponse(status=400)
            window.run_js("void Memorive.chat.openCitation(" + json.dumps(args) + ")")
            bring_product_window_to_front(window, from_browser=True)
        return HTTPResponse(status=204, headers={"Cache-Control": "no-store"})

    class WindowServer(ThreadingMixIn, WSGIServer):
        daemon_threads = True  # a browser can preconnect before the actual click

    class QuietHandler(WSGIRequestHandler):
        def log_request(self, *args):
            pass  # keep citation addresses out of the console

    previous_port = int(port_file.read_text("ascii")) if port_file.exists() else 0
    try:
        server = make_server("127.0.0.1", previous_port, app, server_class=WindowServer, handler_class=QuietHandler)
    except OSError:
        server = make_server("127.0.0.1", 0, app, server_class=WindowServer, handler_class=QuietHandler)
    port = server.server_port
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def close_server():
        server.shutdown()
        server.server_close()

    window = webview.create_window(
        BRAND, url=f"http://127.0.0.1:{port}/", js_api=api, width=1440, height=900, min_size=(960, 640), resizable=True,
        hidden=False, focus=True, on_top=on_top, text_select=True,
        zoomable=False, background_color="#F7F5F1",
    )
    if window is None:
        raise RuntimeError("pywebview window creation cancelled")
    def publish_port():
        pending = port_file.with_suffix(".tmp")
        pending.write_text(str(port), encoding="ascii")
        pending.replace(port_file)
        if packaged:
            _winapi.SetEvent(ready)

    if packaged:
        import _winapi
        ready = _winapi.CreateEventW(0, True, False, event_prefix(workspace) + '.window')

        def close_window_endpoint():
            _winapi.ResetEvent(ready)
            _winapi.CloseHandle(ready)

        window.events.closed += close_window_endpoint
    window.events.closed += close_server
    window.events.loaded += publish_port
    api.attach_window(window)
    api._main_chrome = MainWindowChrome(window, api)
    window.events.before_show += api._main_chrome.install
    return window


def bring_product_window_to_front(window: webview.Window, *, from_browser: bool = False) -> None:
    import clr
    clr.AddReference("System.Windows.Forms")
    from System import Action
    from System.Windows.Forms import FormWindowState

    form = window.native

    def activate() -> None:
        form.Show()
        if form.WindowState == FormWindowState.Minimized:
            form.WindowState = FormWindowState.Normal
        if from_browser:
            # The input that requested this activation went to the browser's UI thread.
            import ctypes
            from ctypes import wintypes
            user32 = ctypes.windll.user32
            user32.GetForegroundWindow.restype = wintypes.HWND
            other = user32.GetWindowThreadProcessId(wintypes.HWND(user32.GetForegroundWindow()), None)
            own = ctypes.windll.kernel32.GetCurrentThreadId()
            attached = user32.AttachThreadInput(own, other, True)
        try:
            form.BringToFront()
            form.Activate()
        finally:
            if from_browser and attached:
                user32.AttachThreadInput(own, other, False)

    # Queued, not waited for: the caller may hold what a call on the window's
    # thread waits for.
    form.BeginInvoke(Action(activate))


def taskbar_is_light() -> bool:
    """Windows colours the taskbar apart from the programs. Windows 10 before 1903 has no such value: always dark."""
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return winreg.QueryValueEx(key, "SystemUsesLightTheme")[0] == 1
    except OSError:
        return False


def configure_main_window_behavior(
    window: webview.Window,
    api: ProductApi,
    *,
    attach_close_handler: bool = True,
) -> dict[str, Any]:
    import clr
    clr.AddReference("System.Windows.Forms")
    clr.AddReference("System.Drawing")
    clr.AddReference("System")
    from Microsoft.Win32 import SystemEvents
    from System import Action
    from System.Drawing import Icon, SystemIcons
    from System.Media import SystemSounds
    from System.Windows.Forms import (
        ContextMenuStrip, FormWindowState, MessageBox, MessageBoxButtons,
        MessageBoxIcon, NotifyIcon, SystemInformation, Timer as FormsTimer,
        ToolStripMenuItem, ToolTipIcon,
    )

    form = window.native
    holder: dict[str, Any] = {}

    def configure() -> None:
        form_handle = int(form.Handle.ToInt64())
        if form_handle in _MAIN_WINDOW_BEHAVIORS:
            holder.update({"already_configured": True, "status": "PASS"})
            return
        notify = NotifyIcon()
        notify.Text = BRAND
        notify.Icon = form.Icon if form.Icon is not None else SystemIcons.Application
        notify.Visible = False
        menu = ContextMenuStrip()
        open_item = ToolStripMenuItem("打开 "+BRAND)
        exit_item = ToolStripMenuItem("退出 "+BRAND)
        menu.Items.Add(open_item)
        menu.Items.Add(exit_item)
        notify.ContextMenuStrip = menu
        notification_timer = FormsTimer()
        notification_timer.Interval = 7000
        state: dict[str, Any] = {
            "notify": notify,
            "menu": menu,
            "handlers": [],
            "hide_count": 0,
            "show_count": 0,
            "ask_count": 0,
            "exit_request_count": 0,
            "last_policy": None,
            "notification_present_count": 0,
            "notification_click_count": 0,
            "notification_sound_count": 0,
            "last_notification": None,
            "blocked_file_navigation_count": 0,
        }

        def match_taskbar(_sender=None, _event=None) -> None:
            """The dark book pages of the logo are lost on a dark taskbar, where they are white. The icon of the
            program file cannot change; its pages have a light rim instead."""
            light = taskbar_is_light()
            if light == state.get("taskbar_light"):
                return
            name = "taskbar-light.ico" if light else "taskbar-dark.ico"
            try:
                icon = Icon(str(resource_root() / "assets" / "illustrations" / name))
                small = Icon(icon, SystemInformation.SmallIconSize)
            except Exception:
                # The file is gone or damaged (a cleaner, an antivirus): the icons stay as they are, and the rest
                # of the window still gets set up. The next change of the settings tries again.
                return
            form.Icon, notify.Icon = icon, small
            state["taskbar_light"] = light

        match_taskbar()
        SystemEvents.UserPreferenceChanged += match_taskbar
        core_webview = form.webview.CoreWebView2
        initial_uri = str(form.webview.Source or "")
        allowed_file_document = initial_uri.split("#", 1)[0].split("?", 1)[0]

        def on_navigation_starting(_sender, event) -> None:
            uri = str(event.Uri or "")
            candidate = uri.split("#", 1)[0].split("?", 1)[0]
            if (
                uri.casefold().startswith("file:")
                and candidate.casefold() != allowed_file_document.casefold()
            ):
                event.Cancel = True
                state["blocked_file_navigation_count"] += 1

        core_webview.NavigationStarting += on_navigation_starting
        state["handlers"].append(on_navigation_starting)

        def show_main(_sender=None, _event=None) -> None:
            form.Show()
            if form.WindowState == FormWindowState.Minimized:
                form.WindowState = FormWindowState.Normal
            form.BringToFront()
            form.Activate()
            notify.Visible = False
            state["show_count"] += 1

        def request_exit(_sender=None, _event=None) -> None:
            state["exit_request_count"] += 1
            notify.Visible = False
            api.exit_application({})

        def on_visible_changed(_sender, _event) -> None:
            if api._exit_requested:
                notify.Visible = False
            elif form.Visible:
                notify.Visible = False
            else:
                notify.Visible = True

        def on_disposed(_sender, _event) -> None:
            SystemEvents.UserPreferenceChanged -= match_taskbar
            notification_timer.Stop()
            notification_timer.Dispose()
            notify.Visible = False
            notify.Dispose()
            menu.Dispose()
            _MAIN_WINDOW_BEHAVIORS.pop(form_handle, None)

        def on_notification_timer(_sender, _event) -> None:
            notification_timer.Stop()
            if bool(form.Visible):
                notify.Visible = False

        def present_notification(request: dict[str, Any]) -> dict[str, Any]:
            if not isinstance(request, dict) or request.get("status") != "DELIVER":
                raise ValueError("WINDOWS_NOTIFICATION_PLAN_INVALID")
            observed: dict[str, Any] = {}

            def show_balloon() -> None:
                notify.BalloonTipTitle = str(request["title"])[:63]
                notify.BalloonTipText = str(request["body"])[:255]
                notify.BalloonTipIcon = getattr(ToolTipIcon, "None")
                notify.Visible = True
                notify.ShowBalloonTip(6000)
                if bool(request.get("play_sound")):
                    SystemSounds.Asterisk.Play()
                    state["notification_sound_count"] += 1
                state["notification_present_count"] += 1
                state["last_notification"] = dict(request)
                notification_timer.Stop()
                notification_timer.Start()
                observed.update(
                    {
                        "notify_icon_visible": bool(notify.Visible),
                        "presentation_count": state["notification_present_count"],
                        "sound_played": bool(request.get("play_sound")),
                        "sound_count": state["notification_sound_count"],
                    }
                )

            if bool(form.InvokeRequired):
                form.Invoke(Action(show_balloon))
            else:
                show_balloon()
            return {
                "schema_version": "DesktopWindowsNotifyIconPresentationReceipt-v1",
                **observed,
                "native_notify_icon_api_called": True,
                "status": "PASS",
            }

        def on_balloon_clicked(_sender, _event) -> None:
            request = state.get("last_notification")
            if not isinstance(request, dict):
                return
            state["notification_click_count"] += 1
            threading.Thread(
                target=lambda: api.activate_notification(
                    {
                        "source_message_id": request.get("source_message_id"),
                        "activation_locator": request.get("activation_locator"),
                    }
                ),
                daemon=True,
            ).start()

        def on_closing() -> bool:
            if api._exit_requested or api._data_moving:  # a move of the data stops there; nothing can be asked
                notify.Visible = False
                return True
            if getattr(api, "_main_chrome", None) is not None:
                state["ask_count"] += 1
                return api._main_chrome.request_close()
            policy = api.get_close_policy()
            state["last_policy"] = dict(policy)
            action = policy["action"]
            if action == "HIDE":
                form.Hide()
                notify.Visible = True
                state["hide_count"] += 1
                return False
            if action == "EXIT":
                request_exit()
                return False

            state["ask_count"] += 1
            active = int(policy["active_job_count"])
            allow_background = bool(policy["keep_tasks_in_background"])
            if active and not allow_background:
                answer = MessageBox.Show(
                    f"仍有 {active} 个任务处于活动状态，且后台继续运行已关闭。\n\n是否退出 {BRAND}？",
                    BRAND,
                    MessageBoxButtons.YesNo,
                    MessageBoxIcon.Warning,
                )
                if str(answer) == "Yes":
                    request_exit()
                return False
            detail = (
                f"当前仍有 {active} 个活动任务。\n\n"
                if active else ""
            )
            answer = MessageBox.Show(
                detail + "选择“是”退出；选择“否”最小化到托盘；选择“取消”返回程序。",
                "关闭 "+BRAND,
                MessageBoxButtons.YesNoCancel,
                MessageBoxIcon.Question,
            )
            rendered = str(answer)
            if rendered == "Yes":
                request_exit()
            elif rendered == "No":
                decision = api.get_close_policy("HIDE")
                if decision["action"] == "HIDE":
                    form.Hide()
                    notify.Visible = True
                    state["hide_count"] += 1
            return False

        open_item.Click += show_main
        def request_exit_intent(_sender=None, _event=None) -> None:
            if getattr(api, "_main_chrome", None) is not None:
                show_main()
                api._main_chrome.request_close(force_ask=True)
            else:
                request_exit()

        def localize_menu(_sender=None, _event=None) -> None:
            language = api._current_preferences().get("language", "zh-CN")
            open_item.Text, exit_item.Text = {
                "en-US": ("Open "+BRAND, "Exit "+BRAND),
                "ja-JP": (BRAND+" を開く", BRAND+" を終了"),
            }.get(language, ("打开 "+BRAND, "退出 "+BRAND))

        exit_item.Click += request_exit_intent
        menu.Opening += localize_menu
        notify.DoubleClick += show_main
        notify.BalloonTipClicked += on_balloon_clicked
        notification_timer.Tick += on_notification_timer
        form.VisibleChanged += on_visible_changed
        form.Disposed += on_disposed
        if attach_close_handler:
            window.events.closing += on_closing
        state["handlers"].extend((
            show_main, request_exit, on_visible_changed, on_disposed,
            on_notification_timer, on_balloon_clicked, on_navigation_starting,
            request_exit_intent, localize_menu, match_taskbar,
        ))
        if attach_close_handler:
            state["handlers"].append(on_closing)
        state["notification_timer"] = notification_timer
        state["present_notification"] = present_notification
        _MAIN_WINDOW_BEHAVIORS[form_handle] = state
        api.attach_notification_presenter(present_notification)
        holder.update({
            "already_configured": False,
            "notify_icon_ready": True,
            "close_handler_ready": attach_close_handler,
            "native_notification_presenter_ready": True,
            "status": "PASS",
        })

    form.Invoke(Action(configure))
    return {"schema_version": "DesktopMainWindowBehaviorReceipt-v1", **holder}
