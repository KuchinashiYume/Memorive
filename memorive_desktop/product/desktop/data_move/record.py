"""<program>/data-moves.json: where the data of this installation was before.

It is in the program folder, which stays where it is. An agent may still name the old place, and records of updates
do (installer/windows/update_transaction.cs).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from memorive.platform.windows_paths import plain_path

FILE = "data-moves.json"
SCHEMA = "MemoriveDataMoves-v1"


def read(program: Path) -> dict:
    try:
        value = json.loads((program / FILE).read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {"schema": SCHEMA, "former": []}
    if not isinstance(value, dict) or value.get("schema") != SCHEMA:
        raise ValueError("DATA_MOVES_RECORD_INVALID")
    return value


def former_data(program: Path) -> list[Path]:
    """The folders that were the data before, the latest last."""
    return [Path(move["data_root"]) for move in read(program)["former"]]


def below(path: Path | str, folder: Path | str) -> Path | None:
    """The part of a path below a folder, however the two are written; None if it is not below it."""
    whole, start = (Path(os.path.abspath(plain_path(value))) for value in (path, folder))
    return whole.relative_to(start) if whole.is_relative_to(start) else None
