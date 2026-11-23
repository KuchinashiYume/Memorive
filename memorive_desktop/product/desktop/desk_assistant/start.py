"""Starting the desk assistant with the program."""
from __future__ import annotations

import threading
from pathlib import Path
from typing import TYPE_CHECKING

from desk_assistant.window import _ASSISTANT_NATIVE_OVERLAYS, apply_assistant_native_presentation, configure_assistant_native
from main_window import bring_product_window_to_front
from product_identity import BRAND
from webview_startup import log_webview_startup_event

if TYPE_CHECKING:
    import webview
    from memorive.desktop.api import ProductApi
    from memorive.desktop.test_console import ConsoleBridge


def create_assistant_window(api: ProductApi, page: Path) -> webview.Window:
    import webview

    assistant_window = webview.create_window(
        BRAND + " 桌面助手",
        url=str(page.resolve()),
        js_api=api,
        width=90,
        height=90,
        # pywebview treats initial x/y as logical coordinates and scales
        # them using whichever monitor creates the HWND. Canonical pet
        # positions are physical virtual-desktop coordinates, so create
        # hidden at a neutral origin and apply the exact native bounds
        # after the handle is ready.
        x=0,
        y=0,
        resizable=False,
        min_size=(90, 90),
        hidden=True,
        frameless=True,
        easy_drag=False,
        shadow=False,
        focus=True,
        on_top=True,
        confirm_close=False,
        transparent=True,
        text_select=False,
        zoomable=False,
        background_color="#000000",
    )
    if assistant_window is None:
        raise RuntimeError("assistant window creation cancelled")
    api.attach_assistant_window(assistant_window)
    return assistant_window


def assistant_loaded(window: webview.Window, assistant_window: webview.Window, api: ProductApi,
                     console_bridge: ConsoleBridge | None, test_mode: bool) -> None:
    log_webview_startup_event("assistant_window_loaded")
    configure_assistant_native(
        assistant_window, api,
        reveal=False,
    )
    log_webview_startup_event("assistant_native_configured")
    if console_bridge is not None:
        from console_expressions import ConsoleExpressionRenderer
        console_bridge._expressions.bind(ConsoleExpressionRenderer(
            window, assistant_window, api, _ASSISTANT_NATIVE_OVERLAYS))
    initial_native_placement = api.assistant_initial_placement()
    api.assistant_move_window({
        "x": int(initial_native_placement["x"]),
        "y": int(initial_native_placement["y"]),
        "persist": False,
    })
    log_webview_startup_event("assistant_native_placed")
    try:
        api.attach_assistant_presenter(
            lambda presentation: apply_assistant_native_presentation(
                assistant_window, presentation
            )
        )
    except RuntimeError as error:
        if str(error) != "ASSISTANT_PRESENTER_ALREADY_ATTACHED":
            raise
    log_webview_startup_event("assistant_native_presenter_attached")
    # The assistant document can issue its first bootstrap before the
    # pywebview ``loaded`` callback attaches the native presenter.  A
    # native-side refresh here closes that race and guarantees that a
    # durable terminal projection reaches the WinForms animation
    # layer at least once after the overlay is ready.
    def bootstrap_native_presenter() -> None:
        try:
            log_webview_startup_event(
                "assistant_native_presenter_bootstrap_begin"
            )
            presenter_projection = api.assistant_bootstrap({})
            log_webview_startup_event(
                "assistant_native_presenter_bootstrap",
                status=presenter_projection.get("status"),
                native_presentation_status=presenter_projection.get(
                    "native_presentation_status"
                ),
                reason_code=(
                    presenter_projection.get("presentation", {}).get(
                        "reason_code"
                    )
                ),
            )
        except Exception as error:
            log_webview_startup_event(
                "assistant_native_presenter_bootstrap_failed",
                error_type=type(error).__name__,
            )

    if not test_mode:
        assistant_preferences = api.call("assistant.preference_get", {})
        log_webview_startup_event("assistant_preferences_loaded")
        if assistant_preferences.get("preferences", {}).get("enabled", True):
            assistant_window.show()
        else:
            assistant_window.hide()
        log_webview_startup_event("assistant_visibility_applied")
    # Delay the worker until this loaded callback has released both
    # the UI thread and any ProductApi lock used by preference reads.
    # Starting it earlier creates a lock-order cycle between the
    # worker's WinForms Invoke and this callback's API call.
    presenter_timer = threading.Timer(0.25, bootstrap_native_presenter)
    presenter_timer.name = "memorive-assistant-presenter-bootstrap"
    presenter_timer.daemon = True
    presenter_timer.start()
    if not test_mode:
        # Schedule the presenter before restoring main-window focus.
        # Some WebView2/WinForms combinations do not return cleanly
        # from the synchronous activation call inside a loaded
        # callback.  That must not suppress terminal-event delivery.
        try:
            bring_product_window_to_front(window)
        except Exception as error:
            log_webview_startup_event(
                "product_window_focus_restore_failed",
                error_type=type(error).__name__,
            )
