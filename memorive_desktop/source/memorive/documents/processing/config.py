"""The pipeline's folders and PDF engines, in one place; each default appears only here, and variables
override the folders. PDF_PRIMARY (marker) is the vault target's engine, and its absence is an
error. PDF_SANDBOX_LIGHT (pypdfium2) is the sandbox target's, which every desktop paper takes
(engines/pdfium_engine.py hands some old fonts to Memorive-PDF). convert(engine=...) overrides.
"""
from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

from memorive.platform.data_folders import default_runtime_root, ops_root


def _resolve(default: Path, *env_names: str) -> Path:
    for name in env_names:
        v = os.environ.get(name)
        if v and v.strip():
            return Path(v)
    return default


# The desktop service binds the four roots to its profile (workflow/executor.py); unbound, they lie
# under the default runtime root (platform/data_folders.py).
VAULT_ROOT = _resolve(default_runtime_root() / "vault", "MEMORIVE_VAULT_ROOT")  # the formal library
OPS_ROOT = ops_root()  # logs, caches, backups
SANDBOX_ROOT = _resolve(default_runtime_root() / "sandbox", "MEMORIVE_DOCUMENT_PROCESSING_SANDBOX_ROOT")
# The native HNSW index on Windows drops index files under a non-ASCII persist path, so the vector
# store has a root of its own that can be set to an ASCII path.
CHROMA_ROOT = _resolve(default_runtime_root() / "vector-store", "MEMORIVE_DOCUMENT_PROCESSING_CHROMA_ROOT")


def root_for(target: str = "sandbox") -> Path:
    if target == "sandbox":
        return SANDBOX_ROOT
    if target == "vault":
        return VAULT_ROOT
    raise ValueError(f"未知 target: {target!r}(应为 'sandbox' | 'vault')")


def library_root(target: str = "sandbox") -> Path:
    return root_for(target) / "文献库"


# ── the two PDF engines ──────────────────────────────────────────
PDF_PRIMARY = "marker"
PDF_SANDBOX_LIGHT = "pypdfium2"


def engine_for(fmt: str, target: str = "sandbox") -> str:
    if fmt == "pdf":
        return PDF_SANDBOX_LIGHT if target == "sandbox" else PDF_PRIMARY
    exact_engines = {
        "txt": "markitdown",
        "md": "passthrough",
        "csv": "markitdown",
        "html": "markitdown",
        "docx": "markitdown",
        "pptx": "markitdown",
        "xlsx": "markitdown",
        "doc": "markitdown",
        "ppt": "markitdown",
        "xls": "markitdown",
        "jpeg": "model_gateway_ocr",
        "png": "model_gateway_ocr",
        "tiff": "model_gateway_ocr",
        # COMPATIBILITY (兼容): RawObject values saved before the formats were told apart. New
        # ingest never emits this generic key.
        "image": "model_gateway_ocr",
    }
    try:
        return exact_engines[fmt]
    except KeyError as exc:
        raise ValueError(
            f"未知格式: {fmt!r};只允许 DOCUMENT-FORMATS 冻结的 14 种格式"
        ) from exc


# ── whether OCR through the gateway is ready ─────────────────────────────
def _bool_setting(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    normalized = raw.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} 必须是 true/false，实际为 {raw!r}")


# Off by default; switched on only in an isolated acceptance run or an approved environment, so the
# code being present does not mean it is in use.
OCR_VIA_MODEL_GATEWAY_READY = _bool_setting("MEMORIVE_DOCUMENT_PROCESSING_OCR_VIA_MODEL_GATEWAY_READY", False)
OCR_PAGE_RENDER_DPI = int(os.environ.get("MEMORIVE_DOCUMENT_PROCESSING_OCR_PAGE_RENDER_DPI") or 200)
if not 72 <= OCR_PAGE_RENDER_DPI <= 400:
    raise ValueError("MEMORIVE_DOCUMENT_PROCESSING_OCR_PAGE_RENDER_DPI 必须在 72..400")

# Fewer characters per page than this from the digital engine means probably a scan, so an empty RawMD
# is refused (real digital pages have far more). A person lets a short document through with
# convert(allow_short=True).
SCAN_SUSPECT_MIN_CHARS_PER_PAGE = int(os.environ.get("MEMORIVE_DOCUMENT_PROCESSING_SCAN_MIN_CHARS_PER_PAGE") or 50)


def _ratio_setting(name: str, default: float) -> float:
    """A threshold between 0 and 1 from the environment; an invalid value raises, so the check is never
    switched off silently."""
    raw = os.environ.get(name)
    try:
        value = float(raw) if raw and raw.strip() else default
    except ValueError as exc:
        raise ValueError(f"{name} 必须是 0～1 之间的数字，实际为 {raw!r}") from exc
    if not 0 < value <= 1:
        raise ValueError(f"{name} 必须满足 0 < value <= 1，实际为 {value!r}")
    return value


# -- PDF text damage (U+FFFD only) --
# The same threshold for the whole text and for each page; with enough bad pages the paper stops. On
# sample papers the readable ones had at most 0.05% replacement characters; damaged ones had 91%, or
# 44 of 200 pages bad.
TEXT_REPLACEMENT_FAIL_RATIO = _ratio_setting(
    "MEMORIVE_DOCUMENT_PROCESSING_TEXT_REPLACEMENT_FAIL_RATIO", 0.20)
CORRUPT_PAGE_FRACTION_FAIL_RATIO = _ratio_setting(
    "MEMORIVE_DOCUMENT_PROCESSING_CORRUPT_PAGE_FRACTION_FAIL_RATIO", 0.20)

# ── Chroma collection names (the sandbox has its own) ──
COLLECTION = {"sandbox": "memorive_sandbox", "vault": "memorive_main"}


def chroma_dir(target: str = "sandbox") -> Path:
    """Chroma's folder, outside the library on an ASCII-only path. Sandbox and vault differ in folder and
    collection; tests can set each folder.
    """
    if target == "sandbox":
        v = os.environ.get("MEMORIVE_DOCUMENT_PROCESSING_SANDBOX_CHROMA_DIR")
        return Path(v) if v and v.strip() else CHROMA_ROOT / "chroma-sandbox-v2"
    if target == "vault":
        v = os.environ.get("MEMORIVE_DOCUMENT_PROCESSING_CHROMA_DIR")
        return Path(v) if v and v.strip() else CHROMA_ROOT / "chroma-vault"
    raise ValueError(f"未知 target: {target!r}(应为 'sandbox' | 'vault')")


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")
