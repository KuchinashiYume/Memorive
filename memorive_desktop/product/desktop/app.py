from __future__ import annotations

import argparse
import ctypes
import json
import logging
import os
import sys
import threading
import urllib.parse
from pathlib import Path
from typing import Any

from active_place import desktop_folder
from app_files import configure_resource_imports, ensure_child, resource_root, write_json_exclusive
from desk_assistant.window import _ASSISTANT_NATIVE_OVERLAYS, apply_assistant_native_presentation, configure_assistant_native
from inbox_drop import attach_inbox_drop_handler
from main_window import bring_product_window_to_front, configure_main_window_behavior
from product_identity import BRAND, BINDING, profile_namespace, sandbox_environment, select_private_test_state
from running_instance import activate_existing_product_window
from webview_startup import (
    install_webview_diagnostics,
    log_webview_startup_event,
    remove_webview_diagnostics,
    webview_storage_selection,
)

SERVICE_MODE_ARG = "--desktop-service-mode"


def run_embedded_service() -> int:
    root = resource_root()
    configure_resource_imports(root)
    forwarded = [argument for argument in sys.argv[1:] if argument != SERVICE_MODE_ARG]
    from memorive.desktop.service.service_main import main as service_main
    return int(service_main(forwarded))


def main() -> int:
    if '--memo-update-maintenance' in sys.argv:
        root = resource_root()
        configure_resource_imports(root)
        from update_maintenance import main as update_maintenance_main
        return update_maintenance_main()
    if "--memo-install-health" in sys.argv:
        root = resource_root()
        configure_resource_imports(root)
        from install_health import main as health_main
        return health_main(root)
    parser = argparse.ArgumentParser()
    parser.add_argument("--desktop-run-root", type=Path)
    parser.add_argument("--desktop-state-dir", type=Path)
    parser.add_argument("--desktop-evidence-dir", type=Path)
    parser.add_argument("--desktop-source-root", type=Path)
    parser.add_argument("--desktop-method-binding", type=Path)
    parser.add_argument("--desktop-test-pdf", type=Path)
    parser.add_argument("--desktop-migrate-private-profile-from")
    parser.add_argument("--desktop-reset-current-private-profile", action="store_true")
    parser.add_argument("--desktop-phase", default="construction-a", choices=["construction-a", "pre-b", "b"])
    parser.add_argument("--desktop-test-mode", action="store_true")
    parser.add_argument("--desktop-secondary-receipt", type=Path)
    parser.add_argument("--memo-automated-acceptance", action="store_true")
    args = parser.parse_args()
    root = resource_root()
    frozen = bool(getattr(sys, "frozen", False))
    configure_resource_imports(root)
    if not frozen:
        # Source checkout: load the same modules the packaged build loads.
        configure_resource_imports(root.parents[1])
    from memorive.desktop.test_console import ConsoleBridge, ConsoleLaunch

    console_launch = ConsoleLaunch.from_environment(Path(sys.executable))
    if console_launch is not None:
        if not frozen:
            raise RuntimeError("CONSOLE_REQUIRES_PACKAGED_EXECUTABLE")
        if (
            args.desktop_run_root is not None
            or args.desktop_state_dir is not None
            or args.desktop_evidence_dir is not None
            or args.desktop_source_root is not None
            or args.desktop_method_binding is not None
            or args.desktop_test_pdf is not None
            or args.desktop_migrate_private_profile_from is not None
            or args.desktop_reset_current_private_profile
            or args.desktop_test_mode
            or args.desktop_secondary_receipt is not None
            or args.memo_automated_acceptance
        ):
            raise RuntimeError("CONSOLE_COMMAND_LINE_OVERRIDE_FORBIDDEN")
    product_profile_root = None
    profile_selection_receipt = None
    if frozen:
        if not args.desktop_test_mode and console_launch is None and BINDING['channel']=='SANDBOX_TEST_ONLY_UNSIGNED':
            product_profile_root = sandbox_environment(sys.executable,os.environ,profile_namespace())
        local_app_data = os.environ.get("LOCALAPPDATA")
        if not local_app_data:
            raise RuntimeError("LOCALAPPDATA is required for the standalone Memorive profile")
        data_root = (
            console_launch.data_root
            if console_launch is not None
            else desktop_folder(local_app_data).resolve()
        )
        run_root = (args.desktop_run_root or data_root).resolve()
        state_dir = (args.desktop_state_dir or (data_root / "state")).resolve()
        if (
            args.desktop_state_dir is None
            and not args.desktop_test_mode
            and console_launch is None
            and BINDING['channel']=='SANDBOX_TEST_ONLY_UNSIGNED'
        ):
            from update_startup import profile_selection
            updated_state, updated_receipt = profile_selection()
            if updated_state is not None:
                if args.desktop_migrate_private_profile_from or args.desktop_reset_current_private_profile:
                    raise RuntimeError('UPDATE_BOUND_PROFILE_RESET_FORBIDDEN')
                state_dir, profile_selection_receipt = updated_state, updated_receipt
            else:
                state_dir,profile_selection_receipt=select_private_test_state(
                    data_root,
                    BINDING['package_id'],
                    migrate_from=args.desktop_migrate_private_profile_from,
                    reset_current=args.desktop_reset_current_private_profile,
                )
        evidence_dir = (args.desktop_evidence_dir or (data_root / "evidence")).resolve()
        source_root = (args.desktop_source_root or (root / "source")).resolve()
        method_binding = (args.desktop_method_binding or (source_root / "facade_method_binding.json")).resolve()
        ensure_child(data_root, state_dir, "state_dir")
        ensure_child(data_root, evidence_dir, "evidence_dir")
        ensure_child(root, source_root, "source_root")
        ensure_child(root, method_binding, "method_binding")
        secondary_receipt = args.desktop_secondary_receipt.resolve() if args.desktop_secondary_receipt else None
        if secondary_receipt is not None:
            ensure_child(data_root, secondary_receipt, "secondary_receipt")
    else:
        required = {
            "--desktop-run-root": args.desktop_run_root,
            "--desktop-state-dir": args.desktop_state_dir,
            "--desktop-evidence-dir": args.desktop_evidence_dir,
            "--desktop-source-root": args.desktop_source_root,
            "--desktop-method-binding": args.desktop_method_binding,
        }
        missing = [name for name, value in required.items() if value is None]
        if missing:
            parser.error("source mode requires " + ", ".join(missing))
        run_root = args.desktop_run_root.resolve()
        state_dir = args.desktop_state_dir.resolve()
        evidence_dir = args.desktop_evidence_dir.resolve()
        source_root = args.desktop_source_root.resolve()
        method_binding = args.desktop_method_binding.resolve()
        ensure_child(run_root, state_dir, "state_dir")
        ensure_child(run_root, evidence_dir, "evidence_dir")
        ensure_child(run_root, source_root, "source_root")
        ensure_child(run_root, method_binding, "method_binding")
        secondary_receipt = args.desktop_secondary_receipt.resolve() if args.desktop_secondary_receipt else None
        if secondary_receipt is not None:
            ensure_child(run_root, secondary_receipt, "secondary_receipt")
    if not source_root.is_dir():
        raise NotADirectoryError(source_root)
    if not method_binding.is_file():
        raise FileNotFoundError(method_binding)
    test_pdf = args.desktop_test_pdf.resolve() if args.desktop_test_pdf else None
    if args.desktop_test_mode:
        if test_pdf is None or not test_pdf.is_file():
            parser.error("--desktop-test-mode requires an existing --desktop-test-pdf")
        if not test_pdf.read_bytes()[:5] == b"%PDF-":
            parser.error("--desktop-test-pdf is not a PDF document")
    state_dir.mkdir(parents=True, exist_ok=True)
    if frozen and console_launch is None and not args.desktop_test_mode:
        from update_startup import initialize_language
        initialize_language(state_dir, product_profile_root)
    evidence_dir.mkdir(parents=True, exist_ok=True)
    if console_launch is not None:
        console_home = console_launch.data_root / "home"
        console_home.mkdir(parents=True, exist_ok=True)
        # The console intentionally removes the real USERPROFILE.  Product
        # defaults that use Path.home() must resolve inside this ephemeral
        # session instead of failing or reaching the daily profile.
        os.environ["USERPROFILE"] = str(console_home)
        os.environ["HOME"] = str(console_home)
    bundle = root / "bundle_integrated.html"
    assistant_bundle = root / "bundle_assistant.html"
    if not bundle.is_file() or not assistant_bundle.is_file():
        raise FileNotFoundError(bundle if not bundle.is_file() else assistant_bundle)
    # Serve the immutable local bundles through pywebview's loopback-only
    # resource server. WebView2 NavigateToString has a 2 MiB ceiling; the
    # bundled PDF renderer intentionally makes the integrated document larger.
    bundle_url = str(bundle.resolve())
    assistant_bundle_url = str(assistant_bundle.resolve())
    if args.memo_automated_acceptance:
        if not frozen or console_launch is not None or args.desktop_test_mode:
            raise RuntimeError("AUTOMATED_ACCEPTANCE_REQUIRES_INSTALLED_PRIVATE_BUILD")
        from private_test_bootstrap import apply as prepare_private_test
        private_test_receipt = prepare_private_test(
            state_dir, Path(sys.executable).parent / 'private-test',
            BINDING.get('private_test_capsule_sha256'))
        from automated_acceptance import run as run_automated_acceptance
        receipt = run_automated_acceptance(
            state_dir, bundle, evidence_dir / 'Memorive-automated-acceptance.json',
            private_receipt=private_test_receipt)
        return 0 if receipt.get('status') == 'PASS' else 1
    if os.name == "nt":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Memorive.Desktop")
    webview_diagnostic_handler: logging.Handler | None = None
    console_bridge: ConsoleBridge | None = None
    webview_storage: dict[str, Any] | None = None
    webview_user_data: Path | None = None
    console_verified_paths: dict[str, str] = {}
    startup_diagnostics: dict[str, Any] = {}
    if console_launch is not None:
        webview_storage = webview_storage_selection(state_dir)
        webview_user_data = Path(webview_storage["storage_path"])
        candidate_paths = {
            "run_root": run_root,
            "state_dir": state_dir,
            "evidence_dir": evidence_dir,
            "webview2": webview_user_data,
            "descriptor_parent": console_launch.descriptor_path.parent,
            "localappdata": Path(os.environ["LOCALAPPDATA"]),
            "appdata": Path(os.environ["APPDATA"]),
            "temp": Path(os.environ["TEMP"]),
            "tmp": Path(os.environ["TMP"]),
            "home": console_home,
        }
        if hasattr(sys, "_MEIPASS"):
            executable_parent = Path(sys.executable).resolve().parent
            # onefile extracts a writable _MEI tree and must prove it is
            # inside DATA_ROOT.  onedir uses the immutable sibling _internal
            # tree; it is installation input, not a session write location.
            if root != executable_parent and executable_parent not in root.parents:
                candidate_paths["pyinstaller_extraction"] = root
        console_verified_paths = console_launch.verify_write_paths(candidate_paths)
        webview_diagnostic_handler, webview_log_path = install_webview_diagnostics(
            evidence_dir, webview_storage
        )
        startup_diagnostics = {
            "storage": webview_storage,
            "log_path": str(webview_log_path),
        }
        console_bridge = ConsoleBridge(
            console_launch,
            system_effects_locked=True,
            package_id="desktop-console",
            verified_write_paths=console_verified_paths,
        )
        console_bridge.start()
        log_webview_startup_event("console_bridge_ready")
    # pywebview initializes the Windows GUI stack during import.  Keep that
    # work behind the console handshake so a safe build can report its
    # INITIALIZING state within the console's fixed launch deadline.
    import webview
    # pywebview 4.x does not expose the module-level ``settings`` mapping
    # introduced by newer releases.  Support both packaged dependency APIs.
    webview_settings = getattr(webview, "settings", None)
    if isinstance(webview_settings, dict):
        webview_settings["ALLOW_DOWNLOADS"] = False
        webview_settings["ALLOW_FILE_URLS"] = False
        webview_settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = False
        webview_settings["REMOTE_DEBUGGING_PORT"] = None
        webview_settings["IGNORE_SSL_ERRORS"] = False
    # Runtime imports fan out across every product controller.  In console
    # mode the authenticated, fail-closed bridge must become reachable first
    # so the independent console can observe INITIALIZING instead of timing
    # out while Python imports the full product graph.
    private_test_receipt = None
    if frozen and not args.desktop_test_mode and console_launch is None:
        from private_test_bootstrap import apply as prepare_private_test
        private_test_receipt = prepare_private_test(state_dir, Path(sys.executable).parent / 'private-test',
            BINDING.get('private_test_capsule_sha256'))
    if console_launch is None and not args.desktop_test_mode:
        # A settings file from a newer version stops the service before it is ready.
        # Say so in the app's own dialog instead of ending without a word.
        from memorive.platform.folders import ProfileFolderManager
        from memorive.desktop.settings.store import file_from_newer_version
        settings_file = ProfileFolderManager(state_dir / "profile").path_for("SETTINGS") / "settings.json"
        if file_from_newer_version(settings_file):
            from startup_notice import show_settings_from_newer_version
            try:
                notice_storage = Path(webview_storage_selection(state_dir)["storage_path"])
            except Exception:
                notice_storage = None  # the notice then uses a temporary browser profile
            return show_settings_from_newer_version(
                webview, bundle=bundle, settings_file=settings_file,
                page_file=state_dir / "profile" / "ui" / "startup_notice.html",
                storage_path=notice_storage, brand=BRAND,
            )
    from memorive.desktop.api import ProductApi
    try:
        session_source_roots = None
        if console_launch is not None:
            local_session_sources = console_launch.data_root / "session-sources"
            session_source_roots = {
                "codex_home": local_session_sources / "codex",
                "claude_home": local_session_sources / "claude",
            }
            for session_source in session_source_roots.values():
                session_source.mkdir(parents=True, exist_ok=True)
        elif args.desktop_test_mode:
            local_session_sources = source_root.parent / "fixtures_analysis" / "local_sources"
            session_source_roots = {
                "codex_home": local_session_sources / "codex",
                "claude_home": local_session_sources / "claude",
            }
        elif frozen and BINDING['channel']=='SANDBOX_TEST_ONLY_UNSIGNED':
            session_mode=str(os.environ.get('MEMORIVE_SESSION_SOURCE_MODE') or 'REAL_LOCAL').strip().upper()
            if session_mode=='ISOLATED_SANDBOX':
                if product_profile_root is None:
                    raise RuntimeError('PRODUCT_PROFILE_BINDING_REQUIRED')
                local_session_sources=product_profile_root/'session_sources'
                session_source_roots={'codex_home':local_session_sources/'codex','claude_home':local_session_sources/'claude'}
                for session_source in session_source_roots.values():
                    session_source.mkdir(parents=True,exist_ok=True)
            elif session_mode!='REAL_LOCAL':
                raise RuntimeError('SESSION_SOURCE_MODE_INVALID')
        api = ProductApi(
            state_dir,
            source_root,
            method_binding,
            system_effects_enabled=bool(
                frozen and not args.desktop_test_mode and console_launch is None
            ),
            session_source_roots=session_source_roots,
            session_visible_ui_reader={} if console_launch is not None else None,
            test_fixture_mode=args.desktop_test_mode,
            private_profile_selection=profile_selection_receipt,
            startup_log_folder=evidence_dir,
        )
        if private_test_receipt:
            from private_test_bootstrap import verify_models
            verify_models(api, state_dir, private_test_receipt)
        if console_bridge is not None:
            console_bridge.bind_product_api(api)
            api._console_bridge = console_bridge
            log_webview_startup_event("console_product_runtime_ready")
    except RuntimeError as error:
        if console_launch is not None:
            if console_bridge is not None:
                console_bridge.close()
            if webview_diagnostic_handler is not None:
                remove_webview_diagnostics(webview_diagnostic_handler)
            raise
        if str(error) != "DESKTOP_INSTANCE_ALREADY_ACTIVE":
            raise
        receipt = activate_existing_product_window(
            Path(sys.executable),
            instance_descriptor=(
                state_dir / "profile" / "ui" / "desktop.instance.json"
            ),
        )
        if secondary_receipt is not None:
            write_json_exclusive(secondary_receipt, receipt)
        return 0 if receipt["status"] in {"PASS", "PARTIAL"} else 2
    except Exception:
        if console_bridge is not None:
            console_bridge.close()
        if webview_diagnostic_handler is not None:
            remove_webview_diagnostics(webview_diagnostic_handler)
        raise
    try:
        if webview_storage is None or webview_user_data is None:
            webview_storage = webview_storage_selection(state_dir)
            webview_user_data = Path(webview_storage["storage_path"])
        if webview_diagnostic_handler is None:
            webview_diagnostic_handler, webview_log_path = install_webview_diagnostics(
                evidence_dir, webview_storage
            )
            startup_diagnostics = {
                "storage": webview_storage,
                "log_path": str(webview_log_path),
            }
        log_webview_startup_event(
            "window_creation_begin",
            test_mode=args.desktop_test_mode,
            phase=args.desktop_phase,
        )
        window = webview.create_window(
            BRAND, url=bundle_url, js_api=api, width=1440, height=900, resizable=True,
            hidden=False, focus=True, on_top=bool(args.desktop_test_mode), text_select=True,
            zoomable=False, background_color="#F7F5F1",
        )
        if window is None:
            raise RuntimeError("pywebview window creation cancelled")
        api.attach_window(window)
        from window_chrome import MainWindowChrome
        api._main_chrome = MainWindowChrome(window, api)
        window.events.before_show += api._main_chrome.install
        assistant_window = webview.create_window(
            BRAND+" 桌面助手",
            url=assistant_bundle_url,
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
        drop_runtime: dict[str, Any] = {
            "ready": threading.Event(),
            "lock": threading.Lock(),
            "attached": False,
            "attach_error": None,
            "attempt_count": 0,
            "success_count": 0,
            "failure_count": 0,
            "last_receipt": None,
            "last_error": None,
            "element": None,
            "callback": None,
        }
        remote_requests: list[dict[str, str]] = []
        loopback_requests: list[dict[str, str]] = []
        def on_request(request) -> None:
            parsed = urllib.parse.urlparse(request.url)
            scheme = parsed.scheme.lower()
            if scheme in {"http", "https", "ws", "wss"}:
                record = {"url": request.url, "method": request.method}
                if (parsed.hostname or "").lower() in {"127.0.0.1", "localhost", "::1"}:
                    loopback_requests.append(record)
                else:
                    remote_requests.append(record)
        window.events.request_sent += on_request
        assistant_window.events.request_sent += on_request
        def on_product_loaded() -> None:
            log_webview_startup_event("product_window_loaded")
            attach_inbox_drop_handler(window, api, drop_runtime)
            log_webview_startup_event("product_inbox_drop_handler_attached")
            configure_main_window_behavior(
                window,
                api,
                attach_close_handler=not args.desktop_test_mode,
            )
            log_webview_startup_event("product_native_behavior_configured")
        def on_assistant_loaded() -> None:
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

            if not args.desktop_test_mode:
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
            if not args.desktop_test_mode:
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
        window.events.loaded += on_product_loaded
        assistant_window.events.loaded += on_assistant_loaded
        result: dict[str, Any] = {}
        if args.desktop_test_mode:
            log_webview_startup_event("webview_start_enter", test_mode=True)
            from self_check.run import run_test
            webview.start(
                func=run_test,
                args=(window, assistant_window, api, evidence_dir, bundle, assistant_bundle,
                      test_pdf, args.desktop_phase, result, remote_requests, loopback_requests,
                      drop_runtime, startup_diagnostics),
                gui="edgechromium", debug=False, http_server=False, private_mode=True,
                storage_path=str(webview_user_data),
            )
            log_webview_startup_event(
                "webview_start_return",
                test_mode=True,
                status=result.get("status"),
            )
            print(json.dumps(result, ensure_ascii=False))
            return 0 if result.get("status") == "PASS" else 1
        log_webview_startup_event("webview_start_enter", test_mode=False)
        webview.start(gui="edgechromium", debug=False, http_server=False, private_mode=True,
                      storage_path=str(webview_user_data))
        log_webview_startup_event("webview_start_return", test_mode=False)
        return 0
    except Exception as error:
        if webview_diagnostic_handler is not None:
            logging.getLogger("memorive.webview_startup").exception(
                "desktop_startup_exception type=%s message=%s",
                type(error).__name__,
                str(error),
            )
        raise
    finally:
        try:
            if console_bridge is not None:
                console_bridge.close()
        finally:
            try:
                api.close()
            finally:
                if webview_diagnostic_handler is not None:
                    remove_webview_diagnostics(webview_diagnostic_handler)


if __name__ == "__main__":
    if not any(value in sys.argv for value in ('--memo-update-maintenance', '--memo-install-health')):
        from update_startup import acquire as acquire_update_instance
        acquire_update_instance()
    if '--memo-native-pdf' in sys.argv:
        root = resource_root()
        configure_resource_imports(root)
        if not getattr(sys, 'frozen', False):
            configure_resource_imports(root.parents[1])
        from memorive.documents.processing.engines.isolated_pdf import main as native_pdf_main
        raise SystemExit(native_pdf_main([v for v in sys.argv[1:] if v != '--memo-native-pdf']))
    if '--memo-bridge' in sys.argv or '--memo-sources' in sys.argv:
        # COMPATIBILITY (兼容): agents on a computer without Python run the memo-research Skill's scripts
        # this way
        # (research/workspace/skill_runner.py says who calls it; DEVELOPING.md, "Compatibility code").
        root = resource_root()
        configure_resource_imports(root)
        if not getattr(sys, 'frozen', False):
            configure_resource_imports(root.parents[1])
        from memorive.research.workspace.skill_runner import run as run_skill_script
        option = '--memo-bridge' if '--memo-bridge' in sys.argv else '--memo-sources'
        raise SystemExit(run_skill_script(option, [v for v in sys.argv[1:] if v != option]))
    if '--memo-agent' in sys.argv or ('--workspace' in sys.argv and any(v in sys.argv for v in ('--mcp','--call','--connector-call'))):
        root=resource_root()
        configure_resource_imports(root)
        if not getattr(sys,'frozen',False):
            configure_resource_imports(root.parents[1])
        from integrated_agent import main as agent_main
        raise SystemExit(agent_main())
    if SERVICE_MODE_ARG in sys.argv:
        raise SystemExit(run_embedded_service())
    raise SystemExit(main())
