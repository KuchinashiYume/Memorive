"""Opening things for the user outside the program (SystemOpenMixin): a file, folder or app link in its
Windows program, a text file in Notepad, a folder or file in Explorer, a web page. The window's methods open
things only through these. A test window (ProductApi(system_effects_enabled=False), as the test console and
the page checks build it) only answers: the methods return as usual and nothing opens.
"""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
from typing import Any
import webbrowser


class SystemOpenMixin:
    _system_effects_enabled: bool

    def _open_externally(self, target: Any, verb: str | None = None) -> None:
        """A file, folder or link (zotero://, shell:AppsFolder\\...) as a double click opens it. With verb "open"
        a file type that has no program fails with WinError 1155 instead of Windows asking for one."""
        if not self._system_effects_enabled:
            return
        if verb is None:
            os.startfile(str(target))
        else:
            os.startfile(str(target), verb)

    def _open_in_text_viewer(self, path: Path) -> None:
        """Notepad, which every Windows has, at a text file."""
        if self._system_effects_enabled:
            viewer = Path(os.environ.get("WINDIR", "C:/Windows")) / "System32/notepad.exe"
            subprocess.Popen([str(viewer), str(path)], shell=False, close_fds=True)

    def _show_in_explorer(self, path: Path, *, select: bool = False) -> int | None:
        """Explorer at a folder, or with select at the file's folder with the file selected. Explorer's process
        id; None in a test window."""
        if not self._system_effects_enabled:
            return None
        arguments = ["explorer.exe", "/select,", str(path)] if select else ["explorer.exe", str(path)]
        return subprocess.Popen(arguments, shell=False, close_fds=True).pid

    def _open_web_page(self, url: str) -> bool:
        """The default browser at url; False when Python found no browser to ask."""
        if not self._system_effects_enabled:
            return True
        return webbrowser.open(url, new=2)