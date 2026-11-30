"""The file type lines of the Windows file dialogs (pywebview's file_types), in the program's language: the
dialog's own words follow Windows, these lines are the program's. Used by the desktop calls that open a file
dialog (desktop/api/inbox_files.py, research_memo.py, settings_page.py) and by the session import
(sessions/companion/desktop.py).
pywebview reads each line as "name (*.a;*.b)" and takes only letters, digits and spaces for the name.
"""
from __future__ import annotations

LANGUAGES = ("zh-CN", "en-US", "ja-JP")
NAMES = {
    "supported": ("支持的文件", "Supported files", "対応ファイル"),
    "all": ("所有文件", "All files", "すべてのファイル"),
    "pdf": ("PDF", "PDF", "PDF"),
    "json": ("JSON 文件", "JSON files", "JSON ファイル"),
    "attachments": ("研究附件", "Research attachments", "研究の添付ファイル"),
    "materials": ("研究资料", "Research materials", "研究資料"),
    "application": ("应用程序", "Application", "アプリケーション"),
}


def file_types(language: str, *rows: tuple[str, str]) -> tuple[str, ...]:
    """One line per (kind in NAMES, patterns), e.g. file_types("ja-JP", ("json", "*.json"))."""
    column = LANGUAGES.index(language) if language in LANGUAGES else 0
    return tuple(f"{NAMES[kind][column]} ({patterns})" for kind, patterns in rows)
