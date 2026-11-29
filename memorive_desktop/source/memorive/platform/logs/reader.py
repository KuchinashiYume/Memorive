"""One module's lines from log.txt, picked by the module field, for troubleshooting (such as handing
them to an AI without the whole log).
"""
from __future__ import annotations

import json
from pathlib import Path

from memorive.platform.logs.config import get_log_path


def extract_module_logs(module: str, *, log_path: Path | str | None = None,
                        out_path: Path | str | None = None) -> list[str]:
    """out_path, if given, also gets the lines; it may not be the log itself."""
    if not isinstance(module, str) or not module.strip():
        raise ValueError("module 必须是非空字符串(不能为空或纯空白)")

    src = Path(log_path) if log_path else get_log_path()
    dst = Path(out_path) if out_path is not None else None
    if dst is not None:
        try:
            same_log = dst.samefile(src)
        except FileNotFoundError:
            same_log = dst.resolve() == src.resolve()
        if same_log:
            raise ValueError(
                "out_path 不能等于源 log.txt(避免把正式日志覆盖成抽取子集;守 append-only 红线)"
            )

    picked: list[str] = []
    if src.exists():
        with src.open("rb") as f:
            # Decode records separately and retain support for CR-only logs.
            for raw in (row for block in f for row in block.splitlines()):
                try:
                    line = raw.decode("utf-8").strip()
                    if not line:
                        continue
                    entry = json.loads(line)
                except (UnicodeDecodeError, json.JSONDecodeError):
                    continue
                if isinstance(entry, dict) and entry.get("module") == module:
                    picked.append(line)

    if dst is not None:
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text("\n".join(picked) + ("\n" if picked else ""), encoding="utf-8")

    return picked
