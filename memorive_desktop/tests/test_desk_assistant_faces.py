"""The desk assistant's faces from an expression pack (product/desktop/desk_assistant/faces.py); drawing is a stand-in,
the last tests draw for real (drawing.py, Windows only)."""
from __future__ import annotations

import os
from pathlib import Path
import sys
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
for folder in (ROOT / "product" / "desktop", ROOT / "source"):
    sys.path.insert(0, str(folder))

from desk_assistant import faces as faces_module  # noqa: E402
from desk_assistant.faces import FACE_POSITIONS, Faces, TextStyle, drawable_looks, input_rows  # noqa: E402

MARK = ROOT / "product" / "desktop" / "assets" / "illustrations" / "memorive-symbol.png"


class Drawing:
    """A drawn step is a word about it."""

    def __init__(self) -> None:
        self.styles: list[TextStyle] = []

    def text_steps(self, text: str, style: TextStyle) -> list[tuple[Any, int]]:
        self.styles.append(style)
        return [(f"text {text}", 0)]

    def picture_steps(self, pictures: list[Path], ms: list[int]) -> list[tuple[Any, int]]:
        if pictures[0].name == "broken.png":
            raise ValueError("not a picture")
        return [(path.name, one) for path, one in zip(pictures, ms)]


def pack(**looks: Any) -> dict[str, Any]:
    return {"root": "C:/pack", "looks": looks, "text_style": {"font": "'Segoe UI', serif", "color": "#804020"}}


def test_every_face_has_something_to_show_whatever_the_pack_lacks() -> None:
    only_idle = drawable_looks(pack(idle=[{"text": "(^_^)"}]), MARK)
    assert set(only_idle) == set(FACE_POSITIONS)
    assert all(variants[0].text == "(^_^)" for variants in only_idle.values())
    for nothing in (None, pack(), pack(idle=[{"image": "a.webp"}], error=[{"image": "b.svg"}])):
        assert all(variants[0].pictures == [MARK] for variants in drawable_looks(nothing, MARK).values())


def test_pictures_gdi_cannot_read_are_left_out() -> None:
    looks = drawable_looks(pack(idle=[{"image": "a.webp"}, {"image": "b.png"}]), MARK)
    assert [v.pictures[0].name for v in looks["idle"]] == ["b.png"]


def test_the_pack_gives_the_texts_their_font_and_colour() -> None:
    drawing = Drawing()
    Faces(drawing, MARK, pack(idle=[{"text": "(^_^)"}]))
    assert drawing.styles == [TextStyle("Segoe UI", (0x80, 0x40, 0x20))]


def test_a_face_shows_the_variant_that_was_picked(monkeypatch: pytest.MonkeyPatch) -> None:
    faces = Faces(Drawing(), MARK, pack(idle=[{"text": "a"}, {"text": "b"}]))
    monkeypatch.setattr(faces_module.random, "randrange", lambda count: count - 1)
    faces.pick("idle")
    assert faces.text("idle") == "b"
    assert faces.bitmap(faces.key("idle", 0, first_step=False)) == "text b"


def test_the_steps_of_a_face_take_turns_by_their_times() -> None:
    frames = {"frames": ["1.png", "2.png", "3.png"], "ms": [100, 50, 200]}
    faces = Faces(Drawing(), MARK, pack(idle=[{"text": "x"}], working=[{**frames, "loop": True}], drag=[{**frames, "loop": False}]))

    def shown(face: str, at_ms: float, first_step: bool = False) -> str:
        return faces.bitmap(faces.key(face, at_ms, first_step=first_step))

    assert [shown("working", at) for at in (0, 99, 100, 149, 150, 349, 350, 460)] == [
        "1.png", "1.png", "2.png", "2.png", "3.png", "3.png", "1.png", "2.png"]
    assert [shown("drag", at) for at in (0, 160, 350, 5000)] == ["1.png", "3.png", "3.png", "3.png"]
    assert shown("working", 160, first_step=True) == "1.png"  # reduced motion


def test_a_picture_that_cannot_be_read_after_all_shows_the_mark() -> None:
    faces = Faces(Drawing(), MARK, pack(idle=[{"text": "x"}], error=[{"image": "broken.png"}]))
    assert faces.bitmap(faces.key("error", 0, first_step=False)) == MARK.name
    assert faces.draw_errors == 1


def test_changing_the_pack_hands_back_what_was_drawn() -> None:
    faces = Faces(Drawing(), MARK, pack(idle=[{"text": "old"}]))
    faces.text_face("step")
    assert sorted(faces.change(pack(idle=[{"text": "new"}]))) == ["text old", "text step"]
    assert faces.text("idle") == "new"


def test_only_the_text_cards_of_saved_and_failed_are_softened() -> None:
    faces = Faces(Drawing(), MARK, pack(idle=[{"text": "x"}], saved=[{"text": "s"}], error=[{"image": "e.png"}]))
    assert faces.softened(faces.key("save-success", 0, first_step=False))
    assert not faces.softened(faces.key("error", 0, first_step=False))
    assert not faces.softened(faces.key("idle", 0, first_step=False))


def test_the_window_takes_clicks_where_the_card_is_and_a_little_around_it() -> None:
    card = bytes(8) + bytes([255]) * 176 + bytes(8)
    rows = input_rows(False, tuple(card if 50 <= y < 142 else bytes(192) for y in range(192)))
    assert rows[0] == (50 + 16 - 12, 8 + 16 - 12, 184 + 16 + 12)
    assert rows[-1][0] == 141 + 16 + 12
    assert input_rows(True, ()) == ()  # a picture: the whole square


windows_only = pytest.mark.skipif(os.name != "nt", reason="GDI+")


@windows_only
def test_a_text_is_drawn_on_a_card_with_transparent_corners() -> None:
    pytest.importorskip("clr")
    from desk_assistant import drawing
    ((bitmap, _ms),) = drawing.text_steps("(・ω・)", TextStyle("Yu Gothic UI", (0x60, 0xB2, 0xC0)))
    rows = drawing.alpha_rows(bitmap)
    assert (len(rows), len(rows[0])) == (192, 192)
    assert rows[0] == bytes(192) and rows[96][96] == 255  # outside the card, on the card
    assert rows[50][8] == 0  # its rounded corner


@windows_only
def test_a_moving_gif_brings_its_own_steps(tmp_path: Path) -> None:
    pytest.importorskip("clr")
    image = pytest.importorskip("PIL.Image")
    from desk_assistant import drawing
    steps = [image.new("RGB", (40, 40), (80 * n, 20, 200 - 60 * n)) for n in range(3)]
    steps[0].save(tmp_path / "move.gif", save_all=True, append_images=steps[1:], duration=[70, 120, 10], loop=0)
    assert [ms for _bitmap, ms in drawing.picture_steps([tmp_path / "move.gif"], [0])] == [70, 120, 100]
    (tmp_path / "move.gif").unlink()  # the file is not held open
