"""Which programs have this installation's Memorive open, so that the user can close them; and their windows."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
from pathlib import Path
from typing import NamedTuple


class _Entry(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("pid", wintypes.DWORD), ("heap", ctypes.c_size_t),
                ("module", wintypes.DWORD), ("threads", wintypes.DWORD), ("parent", wintypes.DWORD), ("priority", wintypes.LONG),
                ("flags", wintypes.DWORD), ("name", wintypes.WCHAR * 260)]


class Process(NamedTuple):
    pid: int
    parent: int
    name: str


def _kernel():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateToolhelp32Snapshot.restype = kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.Process32FirstW.argtypes = kernel.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_Entry)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    return kernel


def running() -> dict[int, Process]:
    kernel = _kernel()
    snapshot = kernel.CreateToolhelp32Snapshot(2, 0)
    found, entry = {}, _Entry(size=ctypes.sizeof(_Entry))
    try:
        more = kernel.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            found[entry.pid] = Process(entry.pid, entry.parent, entry.name)
            more = kernel.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel.CloseHandle(snapshot)
    return found


def _file(pid: int) -> Path | None:
    kernel = _kernel()
    process = kernel.OpenProcess(0x1000, False, pid)
    if not process:
        return None
    try:
        name, size = ctypes.create_unicode_buffer(32768), wintypes.DWORD(32768)
        return Path(name.value) if kernel.QueryFullProcessImageNameW(process, 0, name, ctypes.byref(size)) else None
    finally:
        kernel.CloseHandle(process)


def to_front(program: Path) -> None:
    """The data is being moved or updated, and the program was started meanwhile: the window that shows it comes to the
    front, Memorive's own or that of the update or Setup."""
    user = ctypes.WinDLL("user32", use_last_error=True)

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def look(handle, _):
        owner = wintypes.DWORD()
        user.GetWindowThreadProcessId(wintypes.HWND(handle), ctypes.byref(owner))
        if user.IsWindowVisible(wintypes.HWND(handle)) and owner.value != os.getpid():
            file = _file(owner.value)
            if file is not None and file.name.casefold().startswith("memorive") and (
                    file.name.casefold() != "memorive.exe" or file.is_relative_to(program)):
                if user.IsIconic(wintypes.HWND(handle)):
                    user.ShowWindow(wintypes.HWND(handle), 9)  # as it was before it was minimised
                user.SetForegroundWindow(wintypes.HWND(handle))
        return True

    user.EnumWindows(look, 0)


def users_of(program: Path) -> list[str]:
    """The names of the programs that started this installation's Memorive: an agent, or Memorive itself where the
    user did. Not those that led to this process, nor those it started."""
    processes, own = running(), {os.getpid()}
    pid = os.getpid()
    while (process := processes.get(pid)) is not None and process.parent not in own:
        pid = process.parent
        own.add(pid)
    found = []
    for process in processes.values():
        if process.pid in own or process.name.casefold() != "memorive.exe":
            continue
        file = _file(process.pid)
        if file is None or not file.is_relative_to(program):
            continue
        starter = process
        while (parent := processes.get(starter.parent)) is not None and parent.name.casefold() == "memorive.exe":
            starter = parent
            if starter.pid == os.getpid():
                break
        if starter.pid == os.getpid():
            continue
        parent = processes.get(starter.parent)
        name = parent.name if parent is not None and parent.name.casefold() not in ("explorer.exe", "svchost.exe") else starter.name
        if name not in found:
            found.append(name)
    return found
