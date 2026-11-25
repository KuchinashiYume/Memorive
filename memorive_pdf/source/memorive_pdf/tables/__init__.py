"""Memorive's tables of old fonts. There is one copy, in memorive_desktop/source/memorive/platform/pdf: a checkout reads
it there, and a build puts the two files (old_font_tables.py, old_type1_tables.py) into this folder."""
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if not (_HERE / "old_font_tables.py").is_file():
    __path__.append(str(_HERE.parents[3] / "memorive_desktop/source/memorive/platform/pdf"))
