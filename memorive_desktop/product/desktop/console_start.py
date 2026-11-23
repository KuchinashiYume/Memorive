"""A start by the test console: the session it may use, and the bridge the console talks to.

The console starts the packaged program with the session's folder, name and key in the environment
(memorive/desktop/test_console). Everything the program writes must be inside that folder.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from memorive.desktop.test_console import ConsoleBridge, ConsoleLaunch
from start_options import Places, any_option_given
from webview_startup import log_webview_startup_event


def console_launch(args: argparse.Namespace, frozen: bool) -> ConsoleLaunch | None:
    launch = ConsoleLaunch.from_environment(Path(sys.executable))
    if launch is not None:
        if not frozen:
            raise RuntimeError("CONSOLE_REQUIRES_PACKAGED_EXECUTABLE")
        if any_option_given(args):
            raise RuntimeError("CONSOLE_COMMAND_LINE_OVERRIDE_FORBIDDEN")
    return launch


def use_session_home(launch: ConsoleLaunch) -> None:
    home = _home(launch)
    home.mkdir(parents=True, exist_ok=True)
    # The console intentionally removes the real USERPROFILE.  Product
    # defaults that use Path.home() must resolve inside this ephemeral
    # session instead of failing or reaching the daily profile.
    os.environ["USERPROFILE"] = str(home)
    os.environ["HOME"] = str(home)


def _home(launch: ConsoleLaunch) -> Path:
    return launch.data_root / "home"


def verified_write_paths(launch: ConsoleLaunch, places: Places, root: Path, webview_folder: Path) -> dict[str, str]:
    candidate_paths = {
        "run_root": places.run_root,
        "state_dir": places.state_dir,
        "evidence_dir": places.evidence_dir,
        "webview2": webview_folder,
        "descriptor_parent": launch.descriptor_path.parent,
        "localappdata": Path(os.environ["LOCALAPPDATA"]),
        "appdata": Path(os.environ["APPDATA"]),
        "temp": Path(os.environ["TEMP"]),
        "tmp": Path(os.environ["TMP"]),
        "home": _home(launch),
    }
    if hasattr(sys, "_MEIPASS"):
        executable_parent = Path(sys.executable).resolve().parent
        # onefile extracts a writable _MEI tree and must prove it is
        # inside DATA_ROOT.  onedir uses the immutable sibling _internal
        # tree; it is installation input, not a session write location.
        if root != executable_parent and executable_parent not in root.parents:
            candidate_paths["pyinstaller_extraction"] = root
    return launch.verify_write_paths(candidate_paths)


def start_bridge(launch: ConsoleLaunch, write_paths: dict[str, str]) -> ConsoleBridge:
    bridge = ConsoleBridge(
        launch,
        system_effects_locked=True,
        package_id="desktop-console",
        verified_write_paths=write_paths,
    )
    bridge.start()
    log_webview_startup_event("console_bridge_ready")
    return bridge
