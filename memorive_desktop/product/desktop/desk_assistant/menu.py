"""The desk assistant's right-click menu: open Memorive, up to three shortcuts of the person's own (Settings), the desk
assistant's settings, hide it for now.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

import clr

clr.AddReference("System.Drawing")
clr.AddReference("System.Windows.Forms")
from System.Drawing import Size  # noqa: E402
from System.Windows.Forms import ContextMenuStrip, ToolStripMenuItem, ToolStripSeparator  # noqa: E402

from desk_assistant.actions import HIDE, OPEN_MAIN, OPEN_SETTINGS, Actions  # noqa: E402
from memorive.platform.language.text import choose  # noqa: E402
from product_identity import BRAND  # noqa: E402

if TYPE_CHECKING:
    from desk_assistant.player import Player
    from memorive.desktop.api import ProductApi

SHORTCUTS = 3


def own_words(language: str) -> dict[str, str]:
    """The menu's own items by what they do; the shortcuts' names are the person's."""
    return choose(language,
                  {OPEN_MAIN: "打开 " + BRAND, OPEN_SETTINGS: "桌面助手设置", HIDE: "暂时隐藏"},
                  {OPEN_MAIN: "Open " + BRAND, OPEN_SETTINGS: "Desktop assistant settings", HIDE: "Hide for now"},
                  {OPEN_MAIN: BRAND + " を開く", OPEN_SETTINGS: "デスクトップアシスタントの設定", HIDE: "一時的に隠す"})


class PetMenu:
    def __init__(self, api: ProductApi, actions: Actions, player: Player) -> None:
        self._api = api
        self._actions = actions
        self._player = player
        self.opened = 0
        self.closed = 0
        self.close_reasons: list[str] = []
        self.strip = ContextMenuStrip()
        self.strip.Name = "DesktopNativePetContextMenu"
        self.strip.AutoClose = True
        self.strip.AutoSize = True
        self.strip.ShowCheckMargin = False
        self.strip.ShowImageMargin = False
        self.strip.MaximumSize = Size(320, 0)
        self._own = [self._add(OPEN_MAIN)]
        self.strip.Items.Add(ToolStripSeparator())
        self._shortcuts = [self._add_shortcut(slot) for slot in range(1, SHORTCUTS + 1)]
        self._below_shortcuts = ToolStripSeparator()
        self._below_shortcuts.Visible = False
        self.strip.Items.Add(self._below_shortcuts)
        self._own += [self._add(OPEN_SETTINGS), self._add(HIDE)]
        self._language = "zh-CN"
        self._name_own_items()
        self.strip.Opening += self._on_opening
        self.strip.Opened += self._on_opened
        self.strip.Closed += self._on_closed

    @property
    def open(self) -> bool:
        return bool(self.strip.Visible)

    def _add(self, action_id: str) -> Any:
        item = ToolStripMenuItem("")
        item.Tag = action_id
        item.Click += lambda _sender, _event: self._actions.run(action_id)
        self.strip.Items.Add(item)
        return item

    def _name_own_items(self) -> None:
        """In the settings' language now; the words stay when the settings cannot be read."""
        try:
            self._language = self._api._current_preferences()["language"]
        except Exception:
            pass
        words = own_words(self._language)
        for item in self._own:
            item.Text = words[str(item.Tag)]

    def _add_shortcut(self, slot: int) -> Any:
        item = ToolStripMenuItem("")
        item.Name = f"DesktopAssistantShortcutSlot{slot}"
        item.Visible = False
        item.Click += self._on_shortcut
        self.strip.Items.Add(item)
        return item

    def _on_shortcut(self, sender: Any, _event: Any) -> None:
        target = str(sender.Tag or "")
        if target:
            self._actions.open_shortcut(target)

    def refresh(self) -> None:
        """The words and the shortcuts as they are in the settings now; a place that is not there any more is greyed
        out.

        Reads the preferences directly: api.call lets one call in at a time, and this is the window's thread, which
        must not wait for a long one, nor for one that waits for this thread."""
        self._name_own_items()
        try:
            entries = self._api.assistant_shortcut_entries()
        except Exception:
            entries = []
        shown = 0
        for index, item in enumerate(self._shortcuts):
            entry = entries[index] if index < len(entries) else {}
            name, target = str(entry.get("name") or "").strip(), str(entry.get("target") or "").strip()
            filled = bool(name and target)
            item.Visible = filled
            item.Tag = target if filled else None
            if not filled:
                continue
            try:
                available = bool(self._api.assistant_target_status({"target": target}).get("available"))
            except Exception:
                available = False
            item.Text = name
            item.Enabled = available
            item.ToolTipText = "" if available else choose(
                self._language, "打开位置不可用", "This place is not available", "開く場所が利用できません")
            shown += 1
        self._below_shortcuts.Visible = shown > 0

    def _on_opening(self, _sender: Any, event: Any) -> None:
        if self._player.playing:
            event.Cancel = True
            return
        self.refresh()

    def _on_opened(self, _sender: Any, _event: Any) -> None:
        self.opened += 1
        self._player.cancel_blink()

    def _on_closed(self, _sender: Any, event: Any) -> None:
        self.closed += 1
        self.close_reasons.append(str(event.CloseReason))
        self._player.schedule_blink()
