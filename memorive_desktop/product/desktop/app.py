"""Memorive.exe: which part of the program a start runs, and the start of the desktop program itself.

The background service, the agents' and Skill's command lines, the PDF worker, an update's maintenance and the
installer's check are the same file with an option of their own (the end of this file and the start of main).
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import sys
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any

from app_files import configure_resource_imports, resource_root, write_json_exclusive
from desk_assistant.start import DeskAssistant
from inbox_drop import attach_inbox_drop_handler, new_drop_runtime
from main_window import configure_main_window_behavior, create_main_window
from product_identity import BRAND, BINDING
from running_instance import activate_existing_product_window
from start_options import installed_places, option_parser, self_check_pdf, session_source_roots, source_places
from webview_startup import WebviewStart, log_webview_startup_event, webview_storage_selection

if TYPE_CHECKING:
    from memorive.desktop.api import ProductApi
    from memorive.desktop.test_console import ConsoleBridge
    from start_options import Places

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
    parser = option_parser()
    args = parser.parse_args()
    root = resource_root()
    frozen = bool(getattr(sys, "frozen", False))
    configure_resource_imports(root)
    if not frozen:
        # Source checkout: load the same modules the packaged build loads.
        configure_resource_imports(root.parents[1])
    import console_start

    console_launch = console_start.console_launch(args, frozen)
    places = installed_places(args, root, console_launch) if frozen else source_places(args, parser)
    if not places.source_root.is_dir():
        raise NotADirectoryError(places.source_root)
    if not places.method_binding.is_file():
        raise FileNotFoundError(places.method_binding)
    test_pdf = self_check_pdf(args, parser)
    places.state_dir.mkdir(parents=True, exist_ok=True)
    if frozen and console_launch is None and not args.desktop_test_mode:
        from update_startup import initialize_expressions, initialize_language
        initialize_language(places.state_dir, places.profile_root)
        initialize_expressions(places.state_dir, places.profile_root, places.source_root)
    places.evidence_dir.mkdir(parents=True, exist_ok=True)
    if console_launch is not None:
        console_start.use_session_home(console_launch)
    bundle = root / "bundle_integrated.html"
    if not bundle.is_file():
        raise FileNotFoundError(bundle)
    if args.memo_automated_acceptance:
        if not frozen or console_launch is not None or args.desktop_test_mode:
            raise RuntimeError("AUTOMATED_ACCEPTANCE_REQUIRES_INSTALLED_PRIVATE_BUILD")
        from private_test_bootstrap import apply as prepare_private_test
        private_test_receipt = prepare_private_test(
            places.state_dir, Path(sys.executable).parent / 'private-test',
            BINDING.get('private_test_capsule_sha256'))
        from automated_acceptance import run as run_automated_acceptance
        receipt = run_automated_acceptance(
            places.state_dir, bundle, places.evidence_dir / 'Memorive-automated-acceptance.json',
            private_receipt=private_test_receipt)
        return 0 if receipt.get('status') == 'PASS' else 1
    if os.name == "nt":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Memorive.Desktop")
    webview_start: WebviewStart | None = None
    console_bridge: ConsoleBridge | None = None
    if console_launch is not None:
        storage = webview_storage_selection(places.state_dir)
        write_paths = console_start.verified_write_paths(
            console_launch, places, root, Path(storage["storage_path"]))
        webview_start = WebviewStart(places.evidence_dir, storage)
        console_bridge = console_start.start_bridge(console_launch, write_paths)
    set_up_webview()
    # Runtime imports fan out across every product controller.  In console
    # mode the authenticated, fail-closed bridge must become reachable first
    # so the independent console can observe INITIALIZING instead of timing
    # out while Python imports the full product graph.
    private_test_receipt = None
    if frozen and not args.desktop_test_mode and console_launch is None:
        from private_test_bootstrap import apply as prepare_private_test
        private_test_receipt = prepare_private_test(places.state_dir, Path(sys.executable).parent / 'private-test',
            BINDING.get('private_test_capsule_sha256'))
    if console_launch is None and not args.desktop_test_mode:
        settings_file = settings_from_newer_version(places)
        if settings_file is not None:
            return tell_settings_from_newer_version(places, bundle, settings_file)
    try:
        api = open_profile(args, places, frozen, console_launch, private_test_receipt)
        if console_bridge is not None:
            console_bridge.bind_product_api(api)
            api._console_bridge = console_bridge
            log_webview_startup_event("console_product_runtime_ready")
    except Exception as error:
        if console_launch is None and isinstance(error, RuntimeError) and str(error) == "DESKTOP_INSTANCE_ALREADY_ACTIVE":
            return show_running_program(places)
        if console_bridge is not None:
            console_bridge.close()
        if webview_start is not None:
            webview_start.close()
        raise
    try:
        if webview_start is None:
            webview_start = WebviewStart(places.evidence_dir, webview_storage_selection(places.state_dir))
        return run_windows(args, places, api, webview_start, console_bridge, bundle, test_pdf)
    except Exception as error:
        if webview_start is not None:
            webview_start.failed(error)
        raise
    finally:
        try:
            if console_bridge is not None:
                console_bridge.close()
        finally:
            try:
                api.close()
            finally:
                if webview_start is not None:
                    webview_start.close()


def set_up_webview() -> None:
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


def settings_from_newer_version(places: Places) -> Path | None:
    """The settings file, if a newer version of Memorive wrote it: the service would stop before it is ready."""
    from memorive.platform.folders import ProfileFolderManager
    from memorive.desktop.settings.store import file_from_newer_version
    settings_file = ProfileFolderManager(places.state_dir / "profile").path_for("SETTINGS") / "settings.json"
    return settings_file if file_from_newer_version(settings_file) else None


def tell_settings_from_newer_version(places: Places, bundle: Path, settings_file: Path) -> int:
    """Say so in the app's own dialog instead of ending without a word."""
    import webview
    from startup_notice import show_settings_from_newer_version
    try:
        notice_storage = Path(webview_storage_selection(places.state_dir)["storage_path"])
    except Exception:
        notice_storage = None  # the notice then uses a temporary browser profile
    return show_settings_from_newer_version(
        webview, bundle=bundle, settings_file=settings_file,
        page_file=places.state_dir / "profile" / "ui" / "startup_notice.html",
        storage_path=notice_storage, brand=BRAND,
    )


def open_profile(args: argparse.Namespace, places: Places, frozen: bool, console_launch, private_test_receipt) -> ProductApi:
    from memorive.desktop.api import ProductApi
    api = ProductApi(
        places.state_dir,
        places.source_root,
        places.method_binding,
        system_effects_enabled=bool(
            frozen and not args.desktop_test_mode and console_launch is None
        ),
        session_source_roots=session_source_roots(args, places, console_launch, frozen),
        session_visible_ui_reader={} if console_launch is not None else None,
        test_fixture_mode=args.desktop_test_mode,
        private_profile_selection=places.profile_selection,
        startup_log_folder=places.evidence_dir,
    )
    if private_test_receipt:
        from private_test_bootstrap import verify_models
        verify_models(api, places.state_dir, private_test_receipt)
    return api


def show_running_program(places: Places) -> int:
    receipt = activate_existing_product_window(
        Path(sys.executable),
        instance_descriptor=(
            places.state_dir / "profile" / "ui" / "desktop.instance.json"
        ),
    )
    if places.secondary_receipt is not None:
        write_json_exclusive(places.secondary_receipt, receipt)
    return 0 if receipt["status"] in {"PASS", "PARTIAL"} else 2


def run_windows(args: argparse.Namespace, places: Places, api: ProductApi, webview_start: WebviewStart,
                console_bridge: ConsoleBridge | None, bundle: Path, test_pdf: Path | None) -> int:
    """Show the windows; returns when they are closed."""
    import webview

    log_webview_startup_event(
        "window_creation_begin",
        test_mode=args.desktop_test_mode,
        phase=args.desktop_phase,
    )
    window = create_main_window(api, bundle, on_top=bool(args.desktop_test_mode))
    desk_assistant = DeskAssistant(api, window, console_bridge, test_mode=args.desktop_test_mode)
    window.events.before_show += desk_assistant.start
    drop_runtime = new_drop_runtime()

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
        if getattr(sys, "frozen", False) and not args.desktop_test_mode:
            from active_place import active_place
            from data_move.switch import confirm
            program = active_place(sys.executable).program
            if not confirm(program):  # the data was moved; the window that did it may still be closing
                later = threading.Timer(30, confirm, [program])
                later.daemon = True
                later.start()

    window.events.loaded += on_product_loaded
    if args.desktop_test_mode:
        log_webview_startup_event("webview_start_enter", test_mode=True)
        from self_check.run import Requests, run_test
        result: dict[str, Any] = {}
        webview.start(
            func=run_test,
            args=(window, desk_assistant, api, places.evidence_dir, bundle,
                  test_pdf, args.desktop_phase, result, Requests(window),
                  drop_runtime, webview_start.diagnostics),
            gui="edgechromium", debug=False, http_server=False, private_mode=True,
            storage_path=str(webview_start.folder),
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
                  storage_path=str(webview_start.folder))
    log_webview_startup_event("webview_start_return", test_mode=False)
    return 0


if __name__ == "__main__":
    if sys.argv[1:2] == ['--memo-moved-copy']:  # from StableLaunch (installer/windows/update_entry.cs)
        from active_place import active_place
        from data_move.switch import follow_moved_copy
        from product_identity import _owned_path
        try:
            follow_moved_copy(active_place(_owned_path(sys.executable)).program, Path(sys.argv[2]))
        except (OSError, RuntimeError, ValueError):
            raise SystemExit(1) from None  # not a window of its own: the entry says that the copy cannot be started
        raise SystemExit(0)
    if not any(value in sys.argv for value in ('--memo-update-maintenance', '--memo-install-health')):
        from update_startup import acquire as acquire_update_instance
        try:
            acquire_update_instance()
        except RuntimeError as error:
            if str(error) != 'UPDATE_MAINTENANCE_IN_PROGRESS' or sys.argv[1:]:
                raise
            from active_place import active_place
            from data_move.processes import to_front
            to_front(active_place(sys.executable).program)
            raise SystemExit(3)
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
    if '--memo-rebuild-index' in sys.argv:
        # Rebuild a data folder's index from its files (memorive/research/workspace/rebuild.py; DATA_FILES.md).
        root = resource_root()
        configure_resource_imports(root)
        if not getattr(sys, 'frozen', False):
            configure_resource_imports(root.parents[1])
        from memorive.research.workspace.rebuild import main as rebuild_main
        raise SystemExit(rebuild_main([v for v in sys.argv[1:] if v != '--memo-rebuild-index']))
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
