"""Where the exam packs and their scoring code are. The packs are not public: a private build puts them
in memorive_model_evaluation/assets (in sys._MEIPASS or beside the source). The scorer is
memorive.exams.evaluation, or, without local packs, an installed model_evaluation_quality_sentinel
with its own assets. service_main.py builds executors from exam_package(); manual runs use
local_assets_root().
"""
from __future__ import annotations

from importlib.util import find_spec
from pathlib import Path
import sys

LOCAL_PACKAGE = "memorive.exams.evaluation"
EXTERNAL_PACKAGE = "model_evaluation_quality_sentinel"
ASSET_FOLDER = "memorive_model_evaluation"
# memorive/exams/resources.py -> the source folder (in the packaged app: <_MEIPASS>/source).
SOURCE_ROOT = Path(__file__).resolve().parents[2]


def local_assets_root() -> Path:
    """memorive_model_evaluation/assets: in the packaged app first, then next to the source folder;
    the first that exists, the one next to the source folder when neither does."""
    candidates = []
    frozen_root = getattr(sys, "_MEIPASS", None)
    if isinstance(frozen_root, str) and frozen_root:
        candidates.append(Path(frozen_root).resolve() / ASSET_FOLDER / "assets")
    candidates.append(SOURCE_ROOT / ASSET_FOLDER / "assets")
    return next((path for path in candidates if path.is_dir()), candidates[-1])


def exam_package() -> tuple[str, Path]:
    """The name of the package with the scoring code, and the folder of its exam packs."""
    local = local_assets_root()
    if local.is_dir():
        return LOCAL_PACKAGE, local
    formal = find_spec(EXTERNAL_PACKAGE)
    locations = tuple(formal.submodule_search_locations or ()) if formal else ()
    if len(locations) == 1 and (Path(locations[0]) / "card_reviewer_exam.py").is_file():
        return EXTERNAL_PACKAGE, Path(locations[0]).resolve() / "assets"
    return LOCAL_PACKAGE, local
