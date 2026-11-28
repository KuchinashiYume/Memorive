"""Keeps the temporary cache (staged import copies, emptied by "clear temporary cache") within the
Settings "maximum cache" size. Files that reached the inbox are elsewhere and untouched.
"""
from __future__ import annotations

import shutil
import time
from pathlib import Path

from memorive.platform.windows_paths import windows_io_path

SPARE_SECONDS = 60 * 60     # a batch staged within the last hour may still be on its way into the inbox


def limit(root: Path | str, limit_mb: int, *, now: float | None = None) -> dict[str, int]:
    """Removes the oldest staged batches until under limit_mb; nothing unless it is an int from 128 to
    102400. Batches under an hour old stay; one that cannot be removed waits for the next pass.
    """
    result = {"bytes": 0, "removed": 0, "removed_bytes": 0}
    if isinstance(limit_mb, bool) or not isinstance(limit_mb, int) or not 128 <= limit_mb <= 102400:
        return result
    folder = windows_io_path(Path(root).resolve(strict=False))
    if not folder.is_dir():
        return result
    moment = time.time() if now is None else now
    batches = []
    for child in folder.iterdir():
        try:    # a link or junction is not a batch this program staged: never measured through, never removed
            if not child.is_dir() or child.is_symlink() or getattr(child.lstat(), "st_file_attributes", 0) & 0x400:
                continue
            size = sum(path.stat().st_size for path in child.rglob("*") if path.is_file())
            batches.append((child.stat().st_mtime, size, child))
        except OSError:
            continue
    total = sum(size for _, size, _ in batches)
    for modified, size, child in sorted(batches, key=lambda batch: batch[0]):
        if total <= limit_mb * 1024 * 1024:
            break
        if moment - modified < SPARE_SECONDS:
            continue
        try:
            shutil.rmtree(child)
        except OSError:
            continue
        total -= size
        result["removed"] += 1
        result["removed_bytes"] += size
    result["bytes"] = total
    return result


__all__ = ["limit"]
