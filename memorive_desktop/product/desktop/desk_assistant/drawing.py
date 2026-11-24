"""Drawing the desk assistant's faces with GDI+: a 192 px step of a face, and the 224 px picture that shows it in the
pose of a motion. Only called on the window's thread.
"""
from __future__ import annotations

import ctypes
import hashlib
from pathlib import Path
from typing import Any

import clr

clr.AddReference("System.Drawing")
clr.AddReference("System.Windows.Forms")
from System import Array, Byte  # noqa: E402
from System.Drawing import (  # noqa: E402
    Bitmap, Color, Font, Graphics, GraphicsUnit, Image, Pen, Rectangle, RectangleF, Size, TextureBrush,
)
from System.Drawing.Drawing2D import GraphicsPath, InterpolationMode, PixelOffsetMode, SmoothingMode  # noqa: E402
from System.Drawing.Imaging import (  # noqa: E402
    ColorMatrix, FrameDimension, ImageAttributes, ImageFormat, ImageLockMode, PixelFormat,
)
from System.IO import MemoryStream  # noqa: E402
from System.Windows.Forms import TextFormatFlags, TextRenderer  # noqa: E402

from desk_assistant.faces import TextStyle  # noqa: E402
from desk_assistant.motions import Pose  # noqa: E402

FACE = 192
CANVAS = 224
WINDOW = 90.0  # a pose's offsets are in pixels of the window


def text_steps(text: str, style: TextStyle) -> list[tuple[Any, int]]:
    return [(_card(text, style), 0)]


def picture_steps(pictures: list[Path], ms: list[int]) -> list[tuple[Any, int]]:
    """A GIF that moves brings its own frames and delays; a list of frames is one picture each."""
    steps: list[tuple[Any, int]] = []
    for path, shown_ms in zip(pictures, ms):
        # From memory, so the file is not held open (a pack can be removed while it shows).
        stream = MemoryStream(Array[Byte](Path(path).read_bytes()))
        image = Image.FromStream(stream)
        try:
            dimension = FrameDimension(image.FrameDimensionsList[0])
            count = int(image.GetFrameCount(dimension))
            if count > 1 and len(pictures) == 1:
                delays = bytes(image.GetPropertyItem(0x5100).Value)
                for step in range(count):
                    image.SelectActiveFrame(dimension, step)
                    delay = int.from_bytes(delays[4 * step:4 * step + 4], "little") * 10
                    steps.append((_picture(image), delay if delay >= 20 else 100))
            else:
                steps.append((_picture(image), int(shown_ms)))
        finally:
            image.Dispose()
            stream.Dispose()
    return steps


def _card(text: str, style: TextStyle) -> Any:
    """A text in the pack's colour on a white rounded card.

    GDI text (TextRenderer) is used for its font linking, so every symbol finds a font.
    GDI text does not keep alpha on a transparent bitmap, so the card is drawn opaque
    first and then cut to its rounded shape."""
    left, top, width, height, radius = 8, 50, 176, 92, 18
    card = Bitmap(width, height, PixelFormat.Format24bppRgb)
    card_graphics = Graphics.FromImage(card)
    # NoPrefix: '&' is a character of the faces' encoding animation, not a mnemonic prefix.
    flags = (TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter
             | TextFormatFlags.SingleLine | TextFormatFlags.NoPadding | TextFormatFlags.NoPrefix)
    size = 34
    font = Font(style.font, size, GraphicsUnit.Pixel)
    while TextRenderer.MeasureText(text, font, Size(width, height), flags).Width > width - 16 and size > 14:
        font.Dispose()
        size -= 2
        font = Font(style.font, size, GraphicsUnit.Pixel)
    try:
        card_graphics.Clear(Color.White)
        TextRenderer.DrawText(
            card_graphics, text, font, Rectangle(0, 0, width, height),
            Color.FromArgb(*style.color), Color.White, flags,
        )
    finally:
        font.Dispose()
        card_graphics.Dispose()
    face = Bitmap(FACE, FACE, PixelFormat.Format32bppArgb)
    graphics = Graphics.FromImage(face)
    outline = GraphicsPath()
    texture = TextureBrush(card)
    border = Pen(Color.FromArgb(0xDD, 0xD7, 0xCC), 1.5)
    try:
        graphics.Clear(Color.Transparent)
        graphics.SmoothingMode = SmoothingMode.AntiAlias
        d = 2 * radius
        outline.AddArc(left, top, d, d, 180, 90)
        outline.AddArc(left + width - d, top, d, d, 270, 90)
        outline.AddArc(left + width - d, top + height - d, d, d, 0, 90)
        outline.AddArc(left, top + height - d, d, d, 90, 90)
        outline.CloseFigure()
        texture.TranslateTransform(left, top)
        graphics.FillPath(texture, outline)
        graphics.DrawPath(border, outline)
    finally:
        border.Dispose()
        texture.Dispose()
        outline.Dispose()
        graphics.Dispose()
        card.Dispose()
    return face


def _picture(image: Any) -> Any:
    """A picture of the pack, scaled to fit, on a transparent background."""
    face = Bitmap(FACE, FACE, PixelFormat.Format32bppArgb)
    graphics = Graphics.FromImage(face)
    try:
        graphics.Clear(Color.Transparent)
        graphics.InterpolationMode = InterpolationMode.HighQualityBicubic
        graphics.PixelOffsetMode = PixelOffsetMode.HighQuality
        scale = min(184.0 / max(1, int(image.Width)), 184.0 / max(1, int(image.Height)))
        width, height = float(image.Width) * scale, float(image.Height) * scale
        graphics.DrawImage(image, RectangleF((FACE - width) / 2, (FACE - height) / 2, width, height))
    finally:
        graphics.Dispose()
    return face


def posed(face: Any, pose: Pose, softened: bool) -> Any:
    """The 224 px picture of a drawn face in a pose."""
    canvas = Bitmap(CANVAS, CANVAS, PixelFormat.Format32bppArgb)
    graphics = Graphics.FromImage(canvas)
    attributes = ImageAttributes()
    try:
        graphics.Clear(Color.Transparent)
        graphics.SmoothingMode = SmoothingMode.HighQuality
        graphics.InterpolationMode = InterpolationMode.HighQualityBicubic
        graphics.PixelOffsetMode = PixelOffsetMode.HighQuality
        graphics.TranslateTransform(CANVAS / 2 + pose.offset_x * CANVAS / WINDOW, CANVAS / 2 + pose.offset_y * CANVAS / WINDOW)
        graphics.RotateTransform(pose.rotation_degrees)
        graphics.ScaleTransform(pose.scale, pose.scale)
        matrix = ColorMatrix()
        matrix.Matrix00 = matrix.Matrix11 = matrix.Matrix22 = 1.0
        matrix.Matrix33 = max(0.0, min(1.0, pose.opacity))
        matrix.Matrix44 = 1.0
        if softened:
            # A light white veil; alpha stays, so the edges stay transparent.
            matrix.Matrix00 = matrix.Matrix11 = matrix.Matrix22 = 0.82
            matrix.Matrix40 = matrix.Matrix41 = matrix.Matrix42 = 0.18
        attributes.SetColorMatrix(matrix)
        graphics.DrawImage(
            face, Rectangle(-FACE // 2, -FACE // 2, FACE, FACE), 0, 0, FACE, FACE, GraphicsUnit.Pixel, attributes,
        )
    finally:
        attributes.Dispose()
        graphics.Dispose()
    return canvas


def alpha_rows(bitmap: Any) -> tuple[bytes, ...]:
    """The alpha values of a 32 bpp bitmap, row by row."""
    width, height = int(bitmap.Width), int(bitmap.Height)
    bits = bitmap.LockBits(Rectangle(0, 0, width, height), ImageLockMode.ReadOnly, PixelFormat.Format32bppArgb)
    try:
        stride, address = int(bits.Stride), int(bits.Scan0.ToInt64())
        # Scan0 is the first logical row; the stride is signed for bottom-up storage.
        return tuple(ctypes.string_at(address + y * stride, width * 4)[3::4] for y in range(height))
    finally:
        bitmap.UnlockBits(bits)


def sha256(bitmap: Any) -> str:
    """Of the bitmap as a PNG file."""
    stream = MemoryStream()
    try:
        bitmap.Save(stream, ImageFormat.Png)
        return hashlib.sha256(bytes(stream.ToArray())).hexdigest().upper()
    finally:
        stream.Dispose()
