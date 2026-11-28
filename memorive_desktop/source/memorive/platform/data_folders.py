"""Default data folders for code that runs without the desktop service's MEMORIVE_* bindings
(CorePipelineExecutor._bind_environment): the window process, command-line tools, components called
on their own.
"""
from __future__ import annotations

import os
from pathlib import Path

ENV_OPS_ROOT = "MEMORIVE_OPS_ROOT"


def default_runtime_root() -> Path:
    """The installed and portable app point LOCALAPPDATA into their own data folder
    (product/desktop/product_identity.py), so for them this lies inside it.
    """
    local = os.environ.get("LOCALAPPDATA")
    return (Path(local) / "Memorive" if local else Path.home() / ".memorive") / "runtime"


def ops_root() -> Path:
    """The folder for the log, the model cache, review reports and ledgers."""
    root = os.environ.get(ENV_OPS_ROOT)
    return Path(root) if root else default_runtime_root() / "ops"
