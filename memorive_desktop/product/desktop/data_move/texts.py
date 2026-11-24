"""What the move's window says, in the languages of the window."""
from __future__ import annotations

from typing import Any

from data_move import run

TITLE = {"zh-CN": "更改资料位置", "en-US": "Changing where your data is", "ja-JP": "データの場所を変更"}
_BUTTONS = {
    "cancel": {"zh-CN": "取消", "en-US": "Cancel", "ja-JP": "キャンセル"},
    "go_back": {"zh-CN": "退回原来的位置", "en-US": "Go back to the old place", "ja-JP": "元の場所に戻す"},
    "close": {"zh-CN": "关闭", "en-US": "Close", "ja-JP": "閉じる"},
}
_PHASES = {
    run.WAITING: {"zh-CN": "正在等 Memorive 退出。", "en-US": "Waiting for Memorive to close.", "ja-JP": "Memorive の終了を待っています。"},
    "USERS": {"zh-CN": "这些程序还连着 Memorive：{users}。关掉它们以后就开始。",
              "en-US": "These programs are still connected to Memorive: {users}. The move starts once they are closed.",
              "ja-JP": "次のプログラムがまだ Memorive に接続しています：{users}。閉じると開始します。"},
    run.COPYING: {"zh-CN": "正在复制：{copied} / {total}（{percent}%）。这段时间不能使用 Memorive，原来的资料不会改动。",
                  "en-US": "Copying: {copied} of {total} ({percent}%). Memorive cannot be used meanwhile; the old data is not changed.",
                  "ja-JP": "コピー中：{copied} / {total}（{percent}%）。この間 Memorive は使えません。元のデータは変更されません。"},
    run.SWITCHING: {"zh-CN": "正在切换到新位置。", "en-US": "Switching to the new place.", "ja-JP": "新しい場所に切り替えています。"},
    run.STARTING: {"zh-CN": "正在新位置打开 Memorive。", "en-US": "Opening Memorive at the new place.", "ja-JP": "新しい場所で Memorive を開いています。"},
    run.NOT_SEEN: {"zh-CN": "Memorive 在新位置还没有打开。可以再等一会儿，也可以退回原来的位置。原来的资料没有改动。",
                   "en-US": "Memorive has not opened at the new place yet. You can wait a little longer or go back to the old place. The old data is unchanged.",
                   "ja-JP": "新しい場所で Memorive がまだ開いていません。もう少し待つか、元の場所に戻せます。元のデータは変更されていません。"},
    run.DONE: {"zh-CN": "搬好了。", "en-US": "Done.", "ja-JP": "完了しました。"},
    run.CANCELLED: {"zh-CN": "已取消，资料在原来的位置。", "en-US": "Cancelled. Your data is where it was.", "ja-JP": "取り消しました。データは元の場所にあります。"},
    run.FAILED: {"zh-CN": "没有搬成：{reason}。资料还在原来的位置，Memorive 会照常打开。",
                 "en-US": "The move was not made: {reason}. Your data is where it was and Memorive opens as usual.",
                 "ja-JP": "移動できませんでした：{reason}。データは元の場所にあり、Memorive は通常どおり開きます。"},
}
_REASONS = {
    "DATA_MOVE_NO_SPACE": {"zh-CN": "新位置的空间不够", "en-US": "there is not enough space at the new place", "ja-JP": "新しい場所の空き容量が足りません"},
    "DATA_MOVE_SOURCE_CHANGED": {"zh-CN": "复制时资料一直在变", "en-US": "the data kept changing while it was copied", "ja-JP": "コピー中にデータが変わり続けました"},
    "DATA_MOVE_LINK_IN_DATA": {"zh-CN": "资料里有一个链接文件夹（{detail}）", "en-US": "there is a folder link in the data ({detail})", "ja-JP": "データの中にリンクフォルダーがあります（{detail}）"},
    "STORAGE_COPY_DIFFERS": {"zh-CN": "抄过去的文件和原来的不一样", "en-US": "a copied file differed from the original", "ja-JP": "コピーしたファイルが元と異なりました"},
    "FileNotFoundError": {"zh-CN": "新位置的盘不在了，或者有文件不见了（{detail}）", "en-US": "the drive or a file is no longer there ({detail})", "ja-JP": "ドライブまたはファイルが見つかりません（{detail}）"},
    "PermissionError": {"zh-CN": "有文件打不开或写不进（{detail}）", "en-US": "a file could not be opened or written ({detail})", "ja-JP": "ファイルを開けないか書き込めません（{detail}）"},
}
MAINTENANCE = {"zh-CN": "Memorive 正在更新，完成以后会自动打开。",
               "en-US": "Memorive is being updated and opens when that is done.",
               "ja-JP": "Memorive は更新中です。完了すると自動的に開きます。"}
OVER = (run.DONE, run.CANCELLED)
CANCELLABLE = (run.WAITING, run.COPYING)


def size(value: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit in ("B", "KB") else f"{value:.1f} {unit}"
        value /= 1024
    raise AssertionError


def view(state: dict[str, Any], language: str) -> dict[str, Any]:
    """What the window shows of a state of run.Move: the text, the folders, and the buttons."""
    phase, total = state["phase"], state["total"]
    key = "USERS" if phase == run.WAITING and state["users"] else phase
    reason = _REASONS.get(state["error"], {}).get(language, state["error"] or "").format(detail=state["detail"] or "")
    done = min(state["copied"], total)
    text = _PHASES[key][language].format(users="、".join(state["users"]) if language != "en-US" else ", ".join(state["users"]),
                                         copied=size(done), total=size(total), percent=100 * done // total if total else 0, reason=reason)
    buttons = ["cancel"] if phase in CANCELLABLE else {run.NOT_SEEN: ["go_back"], run.FAILED: ["close"]}.get(phase, [])
    return {"phase": phase, "notice": text, "folders": f"{state['from']}  →  {state['to']}",
            "percent": 100 * done // total if phase == run.COPYING and total else None,
            "buttons": [{"action": action, "label": _BUTTONS[action][language]} for action in buttons]}
