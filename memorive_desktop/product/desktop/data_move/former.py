"""The folder that was the data before: kept until the user deletes it, and then only what is as it was copied."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import stat

from data_move import record
from data_move.copying import LEFT_OUT, tree
from memorive.platform.windows_paths import windows_io_path
from update_maintenance import write


def journal(program: Path, moved_at: str) -> Path:
    """What was copied: the size and the time of the last change of every file, by its path in the folder."""
    return program / "data-move" / f"copied-{''.join(c for c in moved_at if c.isdigit())}.json"


def remember(program: Path, files: dict[str, tuple[int, int]]) -> str:
    name = journal(program, record.now())
    write(name, files)
    return name.name


def remove(program: Path, kept: Path) -> dict:
    """Delete a folder that was the data before. A file that is not as it was copied stays, and is named."""
    former = next((move for move in record.read(program)["former"] if move.get("kept_as") and Path(move["kept_as"]) == kept), None)
    if former is None:
        raise ValueError("DATA_MOVE_NOT_A_FORMER_FOLDER")
    copied = json.loads((program / "data-move" / former["copied"]).read_text(encoding="utf-8"))
    root, removed, stays, here = windows_io_path(kept), 0, [], tree(kept)
    for name, facts in here.files.items():
        if copied.get(name) == list(facts) and _remove(root / name):
            removed += 0 if name in here.same else facts[0]  # a file with several names frees its space once
        else:
            stays.append(name)
    for name in LEFT_OUT:  # written by the program itself
        remove_tree(root / name)
    for name in [*reversed(here.folders), ""]:
        try:
            os.rmdir(root / name)
        except OSError:  # not empty
            pass
    if not kept.exists():
        record.keep_as(program, kept, None)
    return {"removed_bytes": removed, "left": stays}


def _remove(file: Path) -> bool:
    try:
        file.chmod(stat.S_IWRITE)
        file.unlink()
        return True
    except OSError:  # open in another program
        return False


def remove_tree(path: Path) -> None:
    """Delete a file or a folder of the program's own. What is open in another program stays; of a link, what it leads
    to is not touched (os.walk goes into a folder junction, shutil.rmtree does not)."""
    def again(function, name, _error):
        try:
            os.chmod(name, stat.S_IWRITE)
            function(name)
        except OSError:
            pass

    if path.is_dir():
        shutil.rmtree(path, onexc=again)
    else:
        _remove(path)
