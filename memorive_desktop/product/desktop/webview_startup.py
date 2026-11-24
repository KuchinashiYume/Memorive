"""Where WebView2 keeps its browser profile, and the start-up log of the window (evidence/webview_startup_<pid>.log).

WebView2 fails on long paths, so a profile too deep for it gets a short folder in the temporary folder instead, one
of its own for every state folder; a console session's stays inside the session's data.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import logging
import os
import tempfile
import time
from pathlib import Path
from typing import Any

WEBVIEW2_STORAGE_PATH_BUDGET = 96


def _windows_short_existing_path(path: Path) -> Path:
    if os.name != "nt" or not path.is_dir():
        return path
    buffer = ctypes.create_unicode_buffer(32768)
    length = ctypes.windll.kernel32.GetShortPathNameW(
        str(path), buffer, len(buffer)
    )
    if 0 < length < len(buffer):
        return Path(buffer.value)
    return path


def webview_storage_selection(state_dir: Path) -> dict[str, Any]:
    """Select a stable isolated WebView2 profile with legacy-path headroom."""
    state_path = Path(state_dir).resolve()
    state_identity = hashlib.sha256(
        os.path.normcase(str(state_path)).encode("utf-8")
    ).hexdigest()[:20]
    configured = os.environ.get("MEMORIVE_WEBVIEW2_STORAGE_PATH")
    console_root_raw = os.environ.get("MEMORIVE_TEST_CONSOLE_DATA_ROOT")
    console_root: Path | None = None
    if console_root_raw:
        if configured:
            raise RuntimeError("CONSOLE_WEBVIEW_OVERRIDE_FORBIDDEN")
        console_root = Path(console_root_raw).resolve(strict=True)
        requested = (console_root / "webview2").resolve()
        strategy = "console_data_root"
    else:
        requested = (
            Path(configured).expanduser()
            if configured
            else state_path / "webview2-user-data"
        ).resolve()
        strategy = "configured_override" if configured else "state_local"
    selected = requested
    if (
        console_root is None
        and os.name == "nt"
        and len(str(requested)) > WEBVIEW2_STORAGE_PATH_BUDGET
    ):
        bases: set[Path] = set()
        for raw_base in (
            tempfile.gettempdir(),
            os.environ.get("TEMP"),
            os.environ.get("TMP"),
        ):
            if not raw_base:
                continue
            base = Path(raw_base).expanduser().resolve()
            bases.add(base)
            bases.add(_windows_short_existing_path(base))
        candidates = sorted(
            (base / "Memorive-WV2" / state_identity for base in bases),
            key=lambda path: (len(str(path)), os.path.normcase(str(path))),
        )
        if not candidates:
            raise RuntimeError("WEBVIEW2_SHORT_STORAGE_ROOT_UNAVAILABLE")
        selected = candidates[0]
        strategy = "short_temp_isolated"
    if strategy == "short_temp_isolated":
        # Preserve a valid 8.3 form returned by GetShortPathNameW. Calling
        # Path.resolve() here would expand it back to the unsafe long form.
        selected = Path(os.path.abspath(str(selected)))
    else:
        selected = selected.resolve()
    if (
        console_root is None
        and os.name == "nt"
        and len(str(selected)) > WEBVIEW2_STORAGE_PATH_BUDGET
    ):
        raise RuntimeError(
            "WEBVIEW2_STORAGE_PATH_EXCEEDS_SAFE_BUDGET: "
            f"selected_chars={len(str(selected))}, "
            f"budget={WEBVIEW2_STORAGE_PATH_BUDGET}"
        )
    selected.mkdir(parents=True, exist_ok=True)
    console_root_verified = False
    if console_root is not None:
        actual_storage = selected.resolve(strict=True)
        if actual_storage != console_root and console_root not in actual_storage.parents:
            raise RuntimeError("CONSOLE_WEBVIEW_STORAGE_OUTSIDE_DATA_ROOT")
        console_root_verified = True
    return {
        "schema_version": "DesktopWebView2StorageSelection-v1",
        "strategy": strategy,
        "storage_path": str(selected),
        "storage_path_chars": len(str(selected)),
        "requested_path_chars": len(str(requested)),
        "path_budget_chars": WEBVIEW2_STORAGE_PATH_BUDGET,
        "path_budget_enforced": console_root is None,
        "profile_identity": state_identity,
        "configured_override_present": bool(configured),
        "state_dir_unchanged": True,
        "console_data_root_verified": console_root_verified,
    }


def webview_storage_path(state_dir: Path) -> Path:
    return Path(webview_storage_selection(state_dir)["storage_path"])


def install_webview_diagnostics(
    evidence_dir: Path, selection: dict[str, Any]
) -> tuple[logging.Handler, Path]:
    evidence_dir.mkdir(parents=True, exist_ok=True)
    log_path = evidence_dir / f"webview_startup_{os.getpid()}.log"
    handler = logging.FileHandler(log_path, mode="a", encoding="utf-8")
    formatter = logging.Formatter(
        "%(asctime)sZ %(levelname)s %(name)s %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )
    formatter.converter = time.gmtime
    handler.setFormatter(formatter)
    handler.setLevel(logging.INFO)
    logger_names = ("pywebview", "memorive.webview_startup")
    for logger_name in logger_names:
        logger = logging.getLogger(logger_name)
        logger.addHandler(handler)
        if logger.level == logging.NOTSET or logger.level > logging.INFO:
            logger.setLevel(logging.INFO)
    setattr(handler, "_memorive_logger_names", logger_names)
    logging.getLogger("memorive.webview_startup").info(
        "webview_storage_selected %s",
        json.dumps(selection, ensure_ascii=False, sort_keys=True),
    )
    return handler, log_path


def remove_webview_diagnostics(handler: logging.Handler) -> None:
    for logger_name in getattr(handler, "_memorive_logger_names", ()):
        logging.getLogger(logger_name).removeHandler(handler)
    handler.flush()
    handler.close()


def log_webview_startup_event(event: str, **details: Any) -> None:
    logging.getLogger("memorive.webview_startup").info(
        "%s %s",
        event,
        json.dumps(details, ensure_ascii=False, sort_keys=True),
    )


class WebviewStart:
    """One start's WebView2 profile folder and log."""

    def __init__(self, evidence_dir: Path, storage: dict[str, Any]) -> None:
        self.folder = Path(storage["storage_path"])
        self._handler, log_path = install_webview_diagnostics(evidence_dir, storage)
        self.diagnostics = {"storage": storage, "log_path": str(log_path)}

    def failed(self, error: Exception) -> None:
        logging.getLogger("memorive.webview_startup").exception(
            "desktop_startup_exception type=%s message=%s",
            type(error).__name__,
            str(error),
        )

    def close(self) -> None:
        remove_webview_diagnostics(self._handler)
