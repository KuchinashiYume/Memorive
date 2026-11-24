"""What this run of the program was asked to do, and the folders it uses.

Installed, the profile is in LOCALAPPDATA and the program finds it by itself; a console session's is in the session's
own folder. Run from source, every folder is named on the command line.
"""
from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from active_place import desktop_folder
from app_files import ensure_child
from product_identity import BINDING, profile_namespace, sandbox_environment, select_private_test_state

if TYPE_CHECKING:
    from memorive.desktop.test_console import ConsoleLaunch


SELF_CHECK_SESSIONS = "session-sources"  # in the evidence folder: the made-up conversation of the self-check


def option_parser() -> argparse.ArgumentParser:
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
    return parser


def any_option_given(args: argparse.Namespace) -> bool:
    """Whether the command line names a folder or a mode (a console session may not)."""
    return bool(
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
    )


@dataclass(frozen=True)
class Places:
    run_root: Path
    state_dir: Path
    evidence_dir: Path
    source_root: Path
    method_binding: Path
    secondary_receipt: Path | None  # where a second start of the program reports what it did
    profile_root: Path | None = None
    profile_selection: Any = None


def installed_places(args: argparse.Namespace, root: Path, console_launch: ConsoleLaunch | None) -> Places:
    profile_root = None
    profile_selection_receipt = None
    if not args.desktop_test_mode and console_launch is None and BINDING["channel"] == "SANDBOX_TEST_ONLY_UNSIGNED":
        profile_root = sandbox_environment(sys.executable, os.environ, profile_namespace())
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
        and BINDING["channel"] == "SANDBOX_TEST_ONLY_UNSIGNED"
    ):
        from update_startup import profile_selection
        updated_state, updated_receipt = profile_selection()
        if updated_state is not None:
            if args.desktop_migrate_private_profile_from or args.desktop_reset_current_private_profile:
                raise RuntimeError("UPDATE_BOUND_PROFILE_RESET_FORBIDDEN")
            state_dir, profile_selection_receipt = updated_state, updated_receipt
        else:
            state_dir, profile_selection_receipt = select_private_test_state(
                data_root,
                BINDING["package_id"],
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
    return Places(run_root, state_dir, evidence_dir, source_root, method_binding, secondary_receipt,
                  profile_root, profile_selection_receipt)


def source_places(args: argparse.Namespace, parser: argparse.ArgumentParser) -> Places:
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
    places = Places(
        run_root,
        args.desktop_state_dir.resolve(),
        args.desktop_evidence_dir.resolve(),
        args.desktop_source_root.resolve(),
        args.desktop_method_binding.resolve(),
        args.desktop_secondary_receipt.resolve() if args.desktop_secondary_receipt else None,
    )
    ensure_child(run_root, places.state_dir, "state_dir")
    ensure_child(run_root, places.evidence_dir, "evidence_dir")
    ensure_child(run_root, places.source_root, "source_root")
    ensure_child(run_root, places.method_binding, "method_binding")
    if places.secondary_receipt is not None:
        ensure_child(run_root, places.secondary_receipt, "secondary_receipt")
    return places


def self_check_pdf(args: argparse.Namespace, parser: argparse.ArgumentParser) -> Path | None:
    test_pdf = args.desktop_test_pdf.resolve() if args.desktop_test_pdf else None
    if args.desktop_test_mode:
        if test_pdf is None or not test_pdf.is_file():
            parser.error("--desktop-test-mode requires an existing --desktop-test-pdf")
        if not test_pdf.read_bytes()[:5] == b"%PDF-":
            parser.error("--desktop-test-pdf is not a PDF document")
    return test_pdf


def session_source_roots(args: argparse.Namespace, places: Places, console_launch: ConsoleLaunch | None,
                         frozen: bool) -> dict[str, Path] | None:
    """Where Codex and Claude sessions are read from; None: the person's own folders."""
    if console_launch is not None:
        sources = _agent_homes(console_launch.data_root / "session-sources")
    elif args.desktop_test_mode:
        return _agent_homes(places.evidence_dir / SELF_CHECK_SESSIONS)
    elif frozen and BINDING["channel"] == "SANDBOX_TEST_ONLY_UNSIGNED":
        session_mode = str(os.environ.get("MEMORIVE_SESSION_SOURCE_MODE") or "REAL_LOCAL").strip().upper()
        if session_mode == "REAL_LOCAL":
            return None
        if session_mode != "ISOLATED_SANDBOX":
            raise RuntimeError("SESSION_SOURCE_MODE_INVALID")
        if places.profile_root is None:
            raise RuntimeError("PRODUCT_PROFILE_BINDING_REQUIRED")
        sources = _agent_homes(places.profile_root / "session_sources")
    else:
        return None
    for source in sources.values():
        source.mkdir(parents=True, exist_ok=True)
    return sources


def _agent_homes(folder: Path) -> dict[str, Path]:
    return {"codex_home": folder / "codex", "claude_home": folder / "claude"}
