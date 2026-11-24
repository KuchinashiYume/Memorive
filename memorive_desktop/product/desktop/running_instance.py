"""A second start of the program brings the window of the running one to the front."""
from __future__ import annotations

import ctypes
import json
import os
import time
from pathlib import Path
from typing import Any

from product_identity import BRAND


def _read_primary_instance_pid(descriptor: Path | None) -> int | None:
    if descriptor is None:
        return None
    try:
        payload = json.loads(descriptor.read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, UnicodeError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    if payload.get("schema_version") != "DesktopSingleInstanceDescriptor-v1":
        return None
    if payload.get("application_id") != "memorive-desktop":
        return None
    if payload.get("secret_or_credential_present") is not False:
        return None
    primary_pid = payload.get("primary_pid")
    if isinstance(primary_pid, bool) or not isinstance(primary_pid, int) or primary_pid <= 0:
        return None
    return primary_pid


def activate_existing_product_window(
    executable: Path,
    *,
    timeout_seconds: float = 5.0,
    instance_descriptor: Path | None = None,
) -> dict[str, Any]:
    from ctypes import wintypes

    descriptor_primary_pid = _read_primary_instance_pid(instance_descriptor)
    receipt: dict[str, Any] = {
        "schema_version": "DesktopAssistantSecondaryLaunchActivationReceipt-v1",
        "requested_executable": str(executable.resolve()),
        "instance_descriptor": (
            str(instance_descriptor.resolve()) if instance_descriptor is not None else None
        ),
        "descriptor_primary_pid": descriptor_primary_pid,
        "window_title": BRAND,
        "navigation_invoked": False,
        "new_product_instance_created": False,
        "status": "TARGET_NOT_FOUND",
    }
    if os.name != "nt":
        return receipt

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    process_query_limited_information = 0x1000
    expected = os.path.normcase(os.path.realpath(str(executable)))

    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)
    ]
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    def process_image(process_id: int) -> str | None:
        handle = kernel32.OpenProcess(process_query_limited_information, False, process_id)
        if not handle:
            return None
        try:
            buffer = ctypes.create_unicode_buffer(32768)
            size = wintypes.DWORD(len(buffer))
            if not kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
                return None
            return os.path.normcase(os.path.realpath(buffer.value))
        finally:
            kernel32.CloseHandle(handle)

    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.ShowWindowAsync.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.ShowWindowAsync.restype = wintypes.BOOL
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.IsIconic.restype = wintypes.BOOL
    user32.SetWindowPos.argtypes = [
        wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, ctypes.c_int, wintypes.UINT,
    ]
    user32.SetWindowPos.restype = wintypes.BOOL
    user32.BringWindowToTop.argtypes = [wintypes.HWND]
    user32.BringWindowToTop.restype = wintypes.BOOL
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL
    deadline = time.monotonic() + timeout_seconds
    candidates: list[tuple[int, int, bool, bool]] = []
    while time.monotonic() < deadline and not candidates:
        candidates = []
        if descriptor_primary_pid is None:
            descriptor_primary_pid = _read_primary_instance_pid(instance_descriptor)
            receipt["descriptor_primary_pid"] = descriptor_primary_pid

        @callback_type
        def enumerate_window(hwnd: int, _lparam: int) -> bool:
            length = user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            title = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, title, length + 1)
            if title.value != BRAND:
                return True
            process_id = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(process_id))
            candidate_pid = int(process_id.value)
            candidate_image = process_image(candidate_pid)
            executable_path_exact = candidate_image == expected
            descriptor_primary_pid_exact = (
                descriptor_primary_pid is not None
                and candidate_pid == descriptor_primary_pid
            )
            executable_name_exact = bool(
                candidate_image
                and Path(candidate_image).name.casefold() == Path(expected).name.casefold()
            )
            if executable_path_exact or (
                descriptor_primary_pid_exact and executable_name_exact
            ):
                candidates.append(
                    (
                        int(hwnd),
                        candidate_pid,
                        executable_path_exact,
                        descriptor_primary_pid_exact,
                    )
                )
            return True

        user32.EnumWindows(enumerate_window, 0)
        if not candidates:
            time.sleep(0.1)

    if not candidates:
        return receipt

    hwnd, process_id, executable_path_exact, descriptor_primary_pid_exact = candidates[0]
    restored = bool(user32.ShowWindowAsync(hwnd, 9 if user32.IsIconic(hwnd) else 5))
    topmost_raise = bool(user32.SetWindowPos(hwnd, wintypes.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0040))
    topmost_release = bool(user32.SetWindowPos(hwnd, wintypes.HWND(-2), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0040))
    brought = bool(user32.BringWindowToTop(hwnd))
    foreground = bool(user32.SetForegroundWindow(hwnd))
    receipt.update({
        "target_process_id": process_id,
        "target_window_handle": hwnd,
        "executable_path_exact": executable_path_exact,
        "descriptor_primary_pid_exact": descriptor_primary_pid_exact,
        "target_selection": (
            "EXACT_EXECUTABLE_PATH"
            if executable_path_exact
            else "INSTANCE_DESCRIPTOR_PID"
        ),
        "show_or_restore_requested": True,
        "show_window_previous_visibility": restored,
        "temporary_topmost_raise": topmost_raise,
        "temporary_topmost_release": topmost_release,
        "bring_window_to_top": brought,
        "set_foreground_window": foreground,
        "status": "PASS" if topmost_raise and topmost_release and brought else "PARTIAL",
    })
    return receipt
