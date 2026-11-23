"""Starting the desk assistant with the program, and keeping what it shows up to date."""
from __future__ import annotations

import logging
import threading
from typing import TYPE_CHECKING

from main_window import bring_product_window_to_front
from webview_startup import log_webview_startup_event

if TYPE_CHECKING:
    import webview
    from desk_assistant.window import PetWindow
    from memorive.desktop.api import ProductApi
    from memorive.desktop.test_console import ConsoleBridge

REFRESH_SECONDS = 3.0


class Refresh:
    """Asks the program every few seconds what is to be shown. A finished job and a new message ask at once by
    themselves (api/page_events.py); this brings everything else, and what did not get through."""

    def __init__(self, api: ProductApi) -> None:
        self.enabled = True  # the test console's previews and the self-check pause it
        self._api = api
        self._over = threading.Event()

    def start(self) -> None:
        threading.Thread(target=self._run, name="memorive-assistant-refresh", daemon=True).start()

    def stop(self) -> None:
        self._over.set()

    def _run(self) -> None:
        status = None
        while True:
            if self.enabled:
                before, status = status, self._ask()
                if status != before:
                    log_webview_startup_event("assistant_refresh", status=status)
            if self._over.wait(REFRESH_SECONDS):
                return

    def _ask(self) -> str:
        try:
            return str(self._api.assistant_bootstrap({})["native_presentation_status"])
        except Exception as error:  # the service may be starting again; the next one may reach it
            return "ERROR:" + type(error).__name__


class DeskAssistant:
    """The desk assistant of this run of the program."""

    def __init__(self, api: ProductApi, main_window: webview.Window, console_bridge: ConsoleBridge | None, *,
                 test_mode: bool) -> None:
        self.refresh = Refresh(api)
        self.ready = threading.Event()
        self._api = api
        self._main_window = main_window
        self._console_bridge = console_bridge
        self._test_mode = test_mode
        self._pet: PetWindow | None = None

    @property
    def pet(self) -> PetWindow:
        if self._pet is None:
            raise RuntimeError("ASSISTANT_NATIVE_OVERLAY_NOT_READY")
        return self._pet

    def start(self) -> None:
        """The main window is about to be shown: the rest goes on beside it. Not on the window's thread, where a call
        of the program that waits for this thread would never end."""
        threading.Thread(target=self._run, name="memorive-assistant-start", daemon=True).start()

    def _run(self) -> None:
        try:
            self._start()
        except Exception:
            logging.getLogger("memorive.webview_startup").exception("desk_assistant_start_failed")

    def _start(self) -> None:
        from System import Action

        from desk_assistant.presenter import Presenter
        from desk_assistant.window import PetWindow

        api, form = self._api, self._main_window.native
        built: list[PetWindow] = []
        form.Invoke(Action(lambda: built.append(PetWindow(api, form.Icon))))
        pet = self._pet = built[0]
        pet.form.Disposed += lambda _sender, _event: self.refresh.stop()
        api.attach_assistant_window(pet)
        place = api.assistant_initial_placement()
        api.assistant_move_window({"x": int(place["x"]), "y": int(place["y"]), "persist": False})
        api.attach_assistant_presenter(Presenter(api, pet))
        if self._console_bridge is not None:
            from console_expressions import ConsoleExpressionRenderer
            self._console_bridge._expressions.bind(
                ConsoleExpressionRenderer(self._main_window, pet, api, self.refresh))
        log_webview_startup_event("assistant_window_ready")
        if not self._test_mode:
            preferences = api.call("assistant.preference_get", {}).get("preferences", {})
            pet.set_visible(bool(preferences.get("enabled", True)))
            log_webview_startup_event("assistant_visibility_applied")
        self.refresh.start()
        self.ready.set()
        if not self._test_mode:
            # Showing the desk assistant made it the active window.
            bring_product_window_to_front(self._main_window)
