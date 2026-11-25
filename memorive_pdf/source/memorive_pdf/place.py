"""Telling Memorive where this program is.

The user opens the program once. It writes the command that starts it to %LOCALAPPDATA%/Memorive-PDF/program.json of the
Windows account, where Memorive looks before a conversion, and says so in a window. After the folder was moved the
program is opened again; once the folder is deleted, Memorive does without.
"""
import ctypes
import json
import os
import sys
from pathlib import Path

from memorive_pdf import FORMAT, VERSION

# What the window says when it worked, and when it did not.
_TEXTS = {
    "zh": ("Memorive 已经知道 Memorive-PDF {version} 在这里：\n{folder}\n\n以后遇到用了旧字体的 PDF，或它自己打不开的 PDF，"
           "Memorive 会用它转换。挪动这个文件夹以后，再打开一次；不用了，删掉文件夹就行。",
           "没有登记成功：{error}"),
    "ja": ("Memorive-PDF {version} の場所を Memorive に登録しました：\n{folder}\n\n古いフォントの PDF や、Memorive だけでは"
           "開けない PDF の変換に使われます。フォルダーを移動したら、もう一度開いてください。使わなくなったら、フォルダーを"
           "削除してください。",
           "登録できませんでした：{error}"),
    "en": ("Memorive now knows where Memorive-PDF {version} is:\n{folder}\n\nMemorive will use it for PDFs in old fonts and "
           "for PDFs it cannot open by itself. If you move this folder, open the program again; to stop using it, "
           "delete the folder.",
           "Memorive could not be told: {error}"),
}
_INFORMATION, _ERROR = 0x40, 0x10


def record_folder() -> Path:
    """%LOCALAPPDATA%/Memorive-PDF of the Windows account. Memorive gives the programs it starts another LOCALAPPDATA."""
    buffer = ctypes.create_unicode_buffer(32768)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 28, None, 0, buffer):
        raise OSError("LOCALAPPDATA")
    return Path(buffer.value) / "Memorive-PDF"


def command() -> list[str]:
    """What starts this program."""
    if getattr(sys, "frozen", False):
        return [sys.executable]
    return [sys.executable, str(Path(__file__).resolve().parents[1] / "program.py")]


def register(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    new = folder / "program.json.new"
    new.write_text(json.dumps({"format": FORMAT, "version": VERSION, "command": command()}, ensure_ascii=False, indent=2)
                   + "\n", encoding="utf-8")
    os.replace(new, folder / "program.json")


def register_and_say() -> int:
    language = {0x04: "zh", 0x11: "ja"}.get(ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF, "en")
    done, failed = _TEXTS[language]
    try:
        register(record_folder())
        text, icon = done.format(version=VERSION, folder=Path(command()[-1]).parent), _INFORMATION
    except OSError as error:
        text, icon = failed.format(error=error), _ERROR
    _show(text, icon)
    return 0 if icon == _INFORMATION else 1


def _show(text, icon):
    ctypes.windll.user32.MessageBoxW(None, text, "Memorive-PDF", icon)
