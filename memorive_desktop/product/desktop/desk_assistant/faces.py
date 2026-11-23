"""The faces of the expression pack in use.

A face has one or more variants; one is picked each time the face comes on. A variant is a text, a picture, or a
picture with several steps (a moving GIF, a list of frames). Drawn when first shown (drawing.py); the drawn steps
are named <face> (the first step of the first variant), <face>~<variant>#<step>, or text:<text> for the texts of
face_texts.py.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

# The desk assistant's faces and the position of a pack each shows (memorive/desktop/settings/expression_packs.py).
# The names on the left are the test console's too (contracts/extensions/DesktopExpressionConsoleContract-v1.json).
FACE_POSITIONS = {
    "idle": "idle", "blink-open": "open", "blink-closed": "closed", "interaction": "interaction",
    "working": "working", "success": "success", "save-success": "saved", "error": "error",
    "message": "message", "drag": "drag", "sleep": "sleep",
}
TEXT = "text:"


@dataclass
class TextStyle:
    font: str
    color: tuple[int, int, int]


@dataclass
class Variant:
    text: str | None = None
    pictures: list[Path] = field(default_factory=list)
    ms: list[int] = field(default_factory=list)  # how long each step shows
    loop: bool = True
    keys: list[str] = field(default_factory=list)  # its drawn steps


class Drawing(Protocol):
    def text_steps(self, text: str, style: TextStyle) -> list[tuple[Any, int]]: ...
    def picture_steps(self, pictures: list[Path], ms: list[int]) -> list[tuple[Any, int]]: ...
    def sha256(self, bitmap: Any) -> str: ...


def drawable_looks(pack: dict[str, Any] | None, mark: Path) -> dict[str, list[Variant]]:
    """Each face's variants the desk assistant can draw. Pictures GDI+ cannot read (WebP, SVG; they show in the main
    window only) are left out, a face left with none shows idle's, and without a pack, or without an idle it can
    draw, every face is the Memorive mark."""
    from memorive.desktop.settings.expression_packs import PET_TYPES

    def of(face: str) -> list[Variant]:
        variants = []
        for look in (pack or {}).get("looks", {}).get(FACE_POSITIONS[face]) or ():
            if "text" in look:
                variants.append(Variant(text=look["text"]))
                continue
            files = [look["image"]] if "image" in look else look["frames"]
            if all(Path(name).suffix.lower() in PET_TYPES for name in files):
                variants.append(Variant(pictures=[Path(pack["root"]) / name for name in files],
                                        ms=look.get("ms", [0] * len(files)), loop=look.get("loop", True)))
        return variants

    looks = {face: of(face) for face in FACE_POSITIONS}
    for face in FACE_POSITIONS:
        looks[face] = looks[face] or of("idle") or [Variant(pictures=[mark], ms=[0], loop=False)]
    return looks


class Faces:
    def __init__(self, drawing: Drawing, mark: Path, pack: dict[str, Any] | None) -> None:
        self._drawing = drawing
        self._mark = mark
        self._bitmaps: dict[str, Any] = {}
        self.draw_errors = 0
        self._read(pack)

    def _read(self, pack: dict[str, Any] | None) -> None:
        style = (pack or {}).get("text_style") or {}
        font = str(style.get("font") or "").split(",")[0].strip().strip("'\"")
        color = str(style.get("color") or "#60B2C0")  # the logo's teal
        self._style = TextStyle(font or "Yu Gothic UI", (int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)))
        self._looks = drawable_looks(pack, self._mark)
        self._picked: dict[str, int] = {}
        self._bitmaps = {}
        self._hashes: dict[str, str] = {}
        self._softened: set[str] = set()
        self.pictured = any(v.pictures for variants in self._looks.values() for v in variants)
        self._drawn("idle", 0)

    def change(self, pack: dict[str, Any] | None) -> list[Any]:
        """The faces of pack from now on; returns the bitmaps of the faces before, for the caller to let go of."""
        before = list(self._bitmaps.values())
        self._read(pack)
        return before

    def pick(self, face: str) -> None:
        """One of the variants of face, at random; nothing for a text."""
        if face in self._looks:
            self._picked[face] = random.randrange(len(self._looks[face]))

    def text(self, face: str) -> str | None:
        """The text face shows (its picked variant), or None when it shows a picture."""
        if face.startswith(TEXT):
            return face[len(TEXT):]
        variants = self._looks[face]
        return variants[self._picked.get(face, 0) % len(variants)].text

    def text_face(self, text: str) -> str:
        """The face that shows text."""
        face = TEXT + text
        if face not in self._bitmaps:
            self._bitmaps[face] = self._drawing.text_steps(text, self._style)[0][0]
        return face

    def key(self, face: str, elapsed_ms: float, *, first_step: bool) -> str:
        """The drawn step that shows face elapsed_ms after it came on."""
        if face.startswith(TEXT):
            return face
        variant = self._drawn(face, self._picked.get(face, 0))
        if len(variant.keys) == 1 or first_step:
            return variant.keys[0]
        total = sum(variant.ms) or 1
        if not variant.loop and elapsed_ms >= total:
            return variant.keys[-1]
        elapsed_ms %= total
        for key, ms in zip(variant.keys, variant.ms):
            if elapsed_ms < ms:
                return key
            elapsed_ms -= ms
        return variant.keys[-1]

    def bitmap(self, key: str) -> Any:
        return self._bitmaps[key]

    def bitmaps(self) -> list[Any]:
        return list(self._bitmaps.values())

    def softened(self, key: str) -> bool:
        """The text cards of save-success and error show under a light white veil."""
        return key in self._softened

    def sha256(self, key: str) -> str:
        if key not in self._hashes:
            self._hashes[key] = self._drawing.sha256(self._bitmaps[key])
        return self._hashes[key]

    def sha256s(self) -> dict[str, str]:
        """Of everything drawn so far."""
        return {key: self.sha256(key) for key in self._bitmaps}

    def _drawn(self, face: str, index: int) -> Variant:
        variant = self._looks[face][index]
        if not variant.keys:
            try:
                steps = (self._drawing.text_steps(variant.text, self._style) if variant.text is not None
                         else self._drawing.picture_steps(variant.pictures, variant.ms))
            except Exception:
                # A picture GDI+ cannot read after all shows the Memorive mark.
                self.draw_errors += 1
                steps = self._drawing.picture_steps([self._mark], [0])
            variant.keys = [face if index == 0 and step == 0 else f"{face}~{index}#{step}" for step in range(len(steps))]
            variant.ms = [ms for _, ms in steps]
            for key, (bitmap, _ms) in zip(variant.keys, steps):
                self._bitmaps[key] = bitmap
                if variant.text is not None and face in {"save-success", "error"}:
                    self._softened.add(key)
        return variant


def input_rows(pictured: bool, alpha_rows: tuple[bytes, ...]) -> tuple[tuple[int, int, int], ...]:
    """Where the window takes clicks, on its 224 px canvas: (row, left, right). () is the whole square: a picture
    can have any shape. Text faces share one card shape: the drawn idle card (192 px, in the middle of the canvas),
    with some room for rotations and the moves of the motions."""
    if pictured:
        return ()
    room = 12
    rows: list[tuple[int, int] | None] = [None] * 224
    for source_y, alpha in enumerate(alpha_rows):
        solid = [x for x, value in enumerate(alpha) if value > 4]
        if not solid:
            continue
        y = source_y + 16
        left, right = max(0, solid[0] + 16 - room), min(224, solid[-1] + 1 + 16 + room)
        for target in range(max(0, y - room), min(224, y + room + 1)):
            before = rows[target]
            rows[target] = (left, right) if before is None else (min(before[0], left), max(before[1], right))
    return tuple((row, *bounds) for row, bounds in enumerate(rows) if bounds is not None)
