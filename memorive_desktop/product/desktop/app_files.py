"""Where the program's resources are, and the small file helpers of its start-up and self-check.

Packaged, the resources are in the folder PyInstaller unpacks; run from source, beside this file.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any


def resource_root() -> Path:
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)).resolve()


def configure_resource_imports(root: Path) -> None:
    candidates = (root / "source", root / "dependency_overlay")
    for candidate in reversed(candidates):
        if not candidate.is_dir():
            continue
        rendered = str(candidate)
        if rendered not in sys.path:
            sys.path.insert(0, rendered)


def ensure_child(root: Path, target: Path, label: str) -> None:
    try:
        target.relative_to(root)
    except ValueError as error:
        raise RuntimeError(f"{label} must be inside its authorized root: {target}") from error
    if target == root:
        raise RuntimeError(f"{label} may not equal its authorized root")


def write_json_exclusive(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()
