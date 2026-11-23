"""The desk assistant's native window."""
from __future__ import annotations

import hashlib
import queue
import random
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from app_files import resource_root
from assistant_native_motion import (
    assistant_looks,
    AUTO_BLINK_MAX_MS,
    AUTO_BLINK_MIN_MS,
    NATIVE_ANIMATION_FRAME_INTERVAL_MS,
    TERMINAL_ANIMATION_COALESCE_MS,
    auto_blink_completion_plan,
    base_frame_for_presentation,
    face_change_texts,
    public_motion_contract,
    sample_motion,
    should_suppress_presentation_during_auto_blink,
)

if TYPE_CHECKING:
    import webview
    from memorive.desktop.api import ProductApi

_ASSISTANT_NATIVE_OVERLAYS: dict[int, dict[str, Any]] = {}


def configure_assistant_native(
    window: webview.Window,
    api: ProductApi,
    *,
    reveal: bool,
) -> None:
    import clr
    clr.AddReference("System.Windows.Forms")
    clr.AddReference("System.Drawing")
    from System import Action, Array, Byte
    from System.Drawing import Bitmap, Color, Graphics, GraphicsUnit, Image, Point, Rectangle, RectangleF, Region, Size
    from System.Drawing.Drawing2D import InterpolationMode, PixelOffsetMode, SmoothingMode
    from System.Drawing.Imaging import ColorMatrix, FrameDimension, ImageAttributes, ImageFormat, PixelFormat
    from System.IO import MemoryStream
    from System.Windows.Forms import (
        ContextMenuStrip, Cursor, Cursors, MouseButtons, PictureBox,
        PictureBoxSizeMode, Timer as FormsTimer, ToolStripDropDownCloseReason,
        ToolStripMenuItem, ToolStripSeparator,
    )

    form = window.native

    def configure() -> None:
        # Keep antialiased edge coverage through desktop composition. A colour
        # key flattens partial alpha against its matte and creates light fringes.
        from assistant_alpha import LayeredPetSurface
        form.AllowTransparency = True
        form.BackColor = Color.FromArgb(240, 240, 240)
        form.TransparencyKey = Color.Empty
        form.webview.DefaultBackgroundColor = Color.Transparent
        # The WebView is only a pywebview bootstrap carrier. Leaving its child
        # HWND below a moving transparent WinForms surface forces two native
        # composition trees to repaint each other and can expose a white host
        # rectangle or stall the main WebView. The pet is rendered exclusively
        # by the bounded native PictureBox after setup.
        form.webview.Visible = False
        form.webview.Enabled = False
        form.Opacity = 1.0
        form.ShowInTaskbar = False
        form.TopMost = True
        form_handle = int(form.Handle.ToInt64())
        existing = _ASSISTANT_NATIVE_OVERLAYS.get(form_handle)

        def apply_pet_window_region(overlay: dict[str, Any]) -> None:
            """Shape the HWND to the union of the visible sprite frames.

            The top-level native window is already pet-sized. This additional
            region removes its transparent corners from Windows hit testing and
            window selection instead of exposing a rectangular invisible box.
            """
            client_width = max(1, int(form.ClientSize.Width))
            client_height = max(1, int(form.ClientSize.Height))
            from assistant_alpha import pet_canvas_bounds
            canvas_x, canvas_y_offset, canvas_size = pet_canvas_bounds(client_width, client_height)
            mask_runs = tuple(overlay.get("input_mask_runs") or ())
            region = Region()
            region.MakeEmpty()
            if mask_runs:
                for canvas_y, canvas_left, canvas_right in mask_runs:
                    left = canvas_x + int(canvas_left) * canvas_size // 224
                    right = canvas_x + (int(canvas_right) * canvas_size + 223) // 224
                    top = canvas_y_offset + int(canvas_y) * canvas_size // 224
                    bottom = canvas_y_offset + ((int(canvas_y) + 1) * canvas_size + 223) // 224
                    if right > left and bottom > top:
                        region.Union(Rectangle(left, top, right - left, bottom - top))
            else:
                region.Union(Rectangle(canvas_x, canvas_y_offset, canvas_size, canvas_size))
            previous = overlay.get("window_region")
            form.Region = region
            overlay["window_region"] = region
            overlay["window_region_client_size"] = (client_width, client_height)
            if previous is not None:
                previous.Dispose()

        def place_overlay(picture: Any, overlay: dict[str, Any] | None = None) -> None:
            from assistant_alpha import pet_canvas_bounds
            left, top, side = pet_canvas_bounds(form.ClientSize.Width, form.ClientSize.Height)
            picture.Location = Point(left, top)
            picture.Size = Size(side, side)
            if overlay is not None:
                overlay["client_scale"] = (
                    float(side) / 90.0,
                    float(side) / 90.0,
                )
                apply_pet_window_region(overlay)
            picture.BringToFront()
            if overlay is not None and overlay.get("rendered_image") is not None:
                overlay["alpha_surface"].present(overlay["rendered_image"])

        if existing is None:
            # The text style of the pack in use (build_faces sets it): GDI font family and colour.
            text_style: dict[str, Any] = {"family": "Yu Gothic UI", "color": (0x60, 0xB2, 0xC0)}
            mark_path = resource_root() / "assets" / "illustrations" / "memorive-symbol.png"

            def draw_face(text: str) -> Any:
                """One 192 px frame: a text face in the pack's colour (the logo's teal) on a white rounded card.

                GDI text (TextRenderer) is used for its font linking, so every symbol finds a font.
                GDI text does not keep alpha on a transparent bitmap, so the card is drawn opaque
                first and then cut to its rounded shape."""
                from System.Drawing import Font, Pen, TextureBrush
                from System.Drawing.Drawing2D import GraphicsPath
                from System.Windows.Forms import TextFormatFlags, TextRenderer
                left, top, width, height, radius = 8, 50, 176, 92, 18
                card = Bitmap(width, height, PixelFormat.Format24bppRgb)
                card_graphics = Graphics.FromImage(card)
                # NoPrefix: '&' is a character of the faces' encoding animation, not a mnemonic prefix.
                flags = (TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter
                         | TextFormatFlags.SingleLine | TextFormatFlags.NoPadding | TextFormatFlags.NoPrefix)
                size = 34
                family = str(text_style["family"])
                font = Font(family, size, GraphicsUnit.Pixel)
                while TextRenderer.MeasureText(text, font, Size(width, height), flags).Width > width - 16 and size > 14:
                    font.Dispose()
                    size -= 2
                    font = Font(family, size, GraphicsUnit.Pixel)
                try:
                    card_graphics.Clear(Color.White)
                    TextRenderer.DrawText(
                        card_graphics, text, font, Rectangle(0, 0, width, height),
                        Color.FromArgb(*text_style["color"]), Color.White, flags,
                    )
                finally:
                    font.Dispose()
                    card_graphics.Dispose()
                frame = Bitmap(192, 192, PixelFormat.Format32bppArgb)
                frame_graphics = Graphics.FromImage(frame)
                outline = GraphicsPath()
                texture = TextureBrush(card)
                border = Pen(Color.FromArgb(0xDD, 0xD7, 0xCC), 1.5)
                try:
                    frame_graphics.Clear(Color.Transparent)
                    frame_graphics.SmoothingMode = SmoothingMode.AntiAlias
                    d = 2 * radius
                    outline.AddArc(left, top, d, d, 180, 90)
                    outline.AddArc(left + width - d, top, d, d, 270, 90)
                    outline.AddArc(left + width - d, top + height - d, d, d, 0, 90)
                    outline.AddArc(left, top + height - d, d, d, 90, 90)
                    outline.CloseFigure()
                    texture.TranslateTransform(left, top)
                    frame_graphics.FillPath(texture, outline)
                    frame_graphics.DrawPath(border, outline)
                finally:
                    border.Dispose()
                    texture.Dispose()
                    outline.Dispose()
                    frame_graphics.Dispose()
                    card.Dispose()
                return frame

            def draw_picture(image: Any) -> Any:
                """One 192 px frame: a picture of the pack, scaled to fit, on a transparent background."""
                frame = Bitmap(192, 192, PixelFormat.Format32bppArgb)
                graphics = Graphics.FromImage(frame)
                try:
                    graphics.Clear(Color.Transparent)
                    graphics.InterpolationMode = InterpolationMode.HighQualityBicubic
                    graphics.PixelOffsetMode = PixelOffsetMode.HighQuality
                    scale = min(184.0 / max(1, int(image.Width)), 184.0 / max(1, int(image.Height)))
                    width, height = float(image.Width) * scale, float(image.Height) * scale
                    graphics.DrawImage(image, RectangleF((192.0 - width) / 2, (192.0 - height) / 2, width, height))
                finally:
                    graphics.Dispose()
                return frame

            def draw_variant(variant: dict[str, Any]) -> list[tuple[Any, int]]:
                """The drawn steps of one variant with how long each shows: a text face is one card, a GIF that
                moves brings its own frames and delays, frames are one picture each."""
                if "text" in variant:
                    return [(draw_face(variant["text"]), 0)]
                drawn = []
                for path, ms in zip(variant["pictures"], variant["ms"]):
                    # From memory, so the file is not held open (a pack can be removed while it shows).
                    stream = MemoryStream(Array[Byte](Path(path).read_bytes()))
                    image = Image.FromStream(stream)
                    try:
                        dimension = FrameDimension(image.FrameDimensionsList[0])
                        count = int(image.GetFrameCount(dimension))
                        if count > 1 and len(variant["pictures"]) == 1:
                            delays = bytes(image.GetPropertyItem(0x5100).Value)
                            for step in range(count):
                                image.SelectActiveFrame(dimension, step)
                                delay = int.from_bytes(delays[4 * step:4 * step + 4], "little") * 10
                                drawn.append((draw_picture(image), delay if delay >= 20 else 100))
                        else:
                            drawn.append((draw_picture(image), int(ms)))
                    finally:
                        image.Dispose()
                        stream.Dispose()
                return drawn

            def build_faces() -> dict[str, Any]:
                """The faces of the pack in use, read again: each frame's variants (drawn when first shown) and the
                text style. Called at start and when Settings › 表情包 changes the pack (reload_faces)."""
                pack = api.expression_pack_for_assistant()
                style = (pack or {}).get("text_style") or {}
                family = str(style.get("font") or "").split(",")[0].strip().strip("'\"")
                color = str(style.get("color") or "#60B2C0")
                text_style.update(family=family or "Yu Gothic UI",
                                  color=(int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)))
                looks = {name: [dict(variant, keys=[]) for variant in variants]
                         for name, variants in assistant_looks(pack, mark_path).items()}
                return {"looks": looks, "frames": {}, "frame_sha256s": {}, "veiled": set(), "variant": {},
                        "pictured": any("pictures" in v for variants in looks.values() for v in variants),
                        "face_draw_error_count": 0}

            def ensure_drawn(holder: dict[str, Any], name: str, index: int) -> dict[str, Any]:
                """Variant index of frame name, drawn now if it has not been: its steps become frames named
                name (the first step of the first variant), or name~index#step."""
                variant = holder["looks"][name][index]
                if not variant["keys"]:
                    try:
                        drawn = draw_variant(variant)
                    except Exception:
                        # A picture GDI+ cannot read after all shows the Memorive mark.
                        holder["face_draw_error_count"] += 1
                        drawn = draw_variant({"pictures": [mark_path], "ms": [0], "loop": False})
                    variant["keys"] = [name if index == 0 and step == 0 else f"{name}~{index}#{step}"
                                       for step in range(len(drawn))]
                    variant["ms"] = [ms for _, ms in drawn]
                    for key, (bitmap, _ms) in zip(variant["keys"], drawn):
                        holder["frames"][key] = bitmap
                        if "text" in variant and name in {"save-success", "error"}:
                            holder["veiled"].add(key)
                return variant

            def frame_sha256(frame: Any) -> str:
                stream = MemoryStream()
                try:
                    frame.Save(stream, ImageFormat.Png)
                    return hashlib.sha256(bytes(stream.ToArray())).hexdigest().upper()
                finally:
                    stream.Dispose()

            def frame_hash(holder: dict[str, Any], key: str) -> str:
                if key not in holder["frame_sha256s"]:
                    holder["frame_sha256s"][key] = frame_sha256(holder["frames"][key])
                return holder["frame_sha256s"][key]

            def build_input_mask_runs(holder: dict[str, Any]) -> tuple[tuple[int, int, int], ...]:
                if holder["pictured"]:
                    return ()  # a picture face can have any shape: the whole square takes clicks
                from assistant_alpha import bitmap_alpha_rows
                alpha_planes = (bitmap_alpha_rows(holder["frames"]["idle"]),)
                # Rendered frames occupy 16..208 in the 224px transform canvas.
                # Text faces share one card shape: take the idle card and add a small
                # motion allowance so rotations, blink and status animations are not
                # clipped while the transparent corners stay outside the HWND.
                source_rows: list[tuple[int, int] | None] = [None] * 192
                for source_y in range(192):
                    minimum_x = 192
                    maximum_x = -1
                    for source_x in range(192):
                        if any(
                            plane[source_y][source_x] > 4
                            for plane in alpha_planes
                        ):
                            minimum_x = min(minimum_x, source_x)
                            maximum_x = max(maximum_x, source_x)
                    if maximum_x >= minimum_x:
                        source_rows[source_y] = (minimum_x, maximum_x + 1)
                padding = 12
                expanded: list[tuple[int, int] | None] = [None] * 224
                for source_y, bounds in enumerate(source_rows):
                    if bounds is None:
                        continue
                    canvas_y = source_y + 16
                    left = max(0, bounds[0] + 16 - padding)
                    right = min(224, bounds[1] + 16 + padding)
                    for target_y in range(
                        max(0, canvas_y - padding),
                        min(224, canvas_y + padding + 1),
                    ):
                        current = expanded[target_y]
                        expanded[target_y] = (
                            (left, right)
                            if current is None
                            else (min(current[0], left), max(current[1], right))
                        )
                return tuple(
                    (row, bounds[0], bounds[1])
                    for row, bounds in enumerate(expanded)
                    if bounds is not None
                )

            faces = build_faces()
            ensure_drawn(faces, "idle", 0)
            input_mask_runs = build_input_mask_runs(faces)

            picture = PictureBox()
            picture.Name = "DesktopNativePetHitSurface"
            picture.BackColor = Color.Transparent
            picture.Image = faces["frames"]["idle"]
            # Startup and monitor-DPI transitions can temporarily give the
            # host unequal dimensions. Never distort the square sprite canvas.
            picture.SizeMode = PictureBoxSizeMode.Zoom
            picture.Cursor = Cursors.Hand
            picture.TabStop = False

            menu = ContextMenuStrip()
            menu.Name = "DesktopNativePetContextMenu"
            menu.AutoClose = True
            menu.AutoSize = True
            menu.ShowCheckMargin = False
            menu.ShowImageMargin = False
            menu.MaximumSize = Size(320, 0)

            state: dict[str, Any] = {
                "api": api,
                "alpha_surface": LayeredPetSurface(form),
                "picture": picture,
                "menu": menu,
                "handlers": [],
                "menu_open_count": 0,
                "menu_close_count": 0,
                "menu_close_reasons": [],
                "primary_activation_count": 0,
                "last_primary_status": None,
                "last_primary_receipt": None,
                "last_action": None,
                "last_action_status": None,
                "drag": None,
                "drag_move_count": 0,
                "last_drag_target": None,
                "base_frame": "idle",
                "text_plan": [],
                "face_change_count": 0,
                "recent_clicks": [],
                "animation_state": "STATIC",
                "animation_sequence": ["idle"],
                "animation_started_at": 0.0,
                "animation_locked": False,
                "animation_source": None,
                "reduced_motion": False,
                "current_frame": "idle",
                "current_frame_sha256": frame_hash(faces, "idle"),
                "look_name": None,
                "look_started": 0.0,
                "picked": None,
                "last_transform": {},
                "current_transform": None,
                "rendered_image": None,
                "render_cache": {},
                "render_cache_limit": 256,
                "input_mask_runs": input_mask_runs,
                "window_region": None,
                "window_region_client_size": None,
                "interaction_animation_count": 0,
                "animation_completed_count": 0,
                "auto_blink_count": 0,
                "auto_blink_due_ms": None,
                "auto_blink_preserved_count": 0,
                "auto_blink_restore_frame": None,
                "auto_blink_discarded_queue_count": 0,
                "last_presentation_signature": None,
                "presentation_apply_count": 0,
                "presentation_reason_code": "NO_ACTIVE_REAL_JOB",
                "active_presentation_receipt": None,
                "active_presentation_signature": None,
                "presentation_queue": [],
                "queued_presentation_count": 0,
                "animation_tick_index": 0,
                "last_success_animation_at": 0.0,
                "terminal_animation_started_count": 0,
                "coalesced_terminal_count": 0,
                "interrupted_presentation_count": 0,
                "receipt_record_error_count": 0,
                **faces,
            }

            def presentation_frame_name(
                motion_name: str, sampled_frame: str, *, done: bool = False
            ) -> str:
                if done:
                    return sampled_frame
                normalized = str(motion_name).upper()
                if normalized == "ERROR" and "error" in state["looks"]:
                    return "error"
                if (
                    normalized == "SUCCESS"
                    and state.get("presentation_reason_code")
                    == "LOCAL_UI_SAVE_SUCCESS"
                    and "save-success" in state["looks"]
                ):
                    return "save-success"
                if normalized == "MESSAGE" and sampled_frame == "interaction":
                    return "message"
                return sampled_frame

            receipt_queue: queue.Queue[dict[str, Any] | None] = queue.Queue()

            def record_presentation_receipts() -> None:
                while True:
                    payload = receipt_queue.get()
                    try:
                        if payload is None:
                            return
                        api.record_assistant_presentation_receipt(payload)
                    except Exception:
                        state["receipt_record_error_count"] += 1
                    finally:
                        receipt_queue.task_done()

            receipt_worker = threading.Thread(
                target=record_presentation_receipts,
                name="memorive-assistant-receipt-writer",
                daemon=True,
            )
            receipt_worker.start()
            state["receipt_queue"] = receipt_queue
            state["receipt_worker"] = receipt_worker
            state["enqueue_presentation_receipt"] = (
                lambda payload: receipt_queue.put(dict(payload))
            )

            animation_timer = FormsTimer()
            animation_timer.Interval = NATIVE_ANIMATION_FRAME_INTERVAL_MS
            auto_blink_timer = FormsTimer()
            drag_timer = FormsTimer()
            drag_timer.Interval = 16

            def render_frame(
                frame_name: str,
                offset_x: float = 0.0,
                offset_y: float = 0.0,
                rotation_degrees: float = 0.0,
                scale: float = 1.0,
                opacity: float = 1.0,
            ) -> Any:
                source_frame = state["frames"].get(frame_name, state["frames"]["idle"])
                canvas = Bitmap(224, 224, PixelFormat.Format32bppArgb)
                graphics = Graphics.FromImage(canvas)
                attributes = ImageAttributes()
                try:
                    graphics.Clear(Color.Transparent)
                    graphics.SmoothingMode = SmoothingMode.HighQuality
                    graphics.InterpolationMode = InterpolationMode.HighQualityBicubic
                    graphics.PixelOffsetMode = PixelOffsetMode.HighQuality
                    graphics.TranslateTransform(
                        112.0 + float(offset_x) * 224.0 / 90.0,
                        112.0 + float(offset_y) * 224.0 / 90.0,
                    )
                    graphics.RotateTransform(float(rotation_degrees))
                    graphics.ScaleTransform(float(scale), float(scale))
                    matrix = ColorMatrix()
                    matrix.Matrix00 = 1.0
                    matrix.Matrix11 = 1.0
                    matrix.Matrix22 = 1.0
                    matrix.Matrix33 = max(0.0, min(1.0, float(opacity)))
                    matrix.Matrix44 = 1.0
                    if frame_name in state["veiled"]:
                        # A light white veil softens the text cards of save-success and error.
                        # Preserve alpha so the native pet keeps transparent edges.
                        matrix.Matrix00 = 0.82
                        matrix.Matrix11 = 0.82
                        matrix.Matrix22 = 0.82
                        matrix.Matrix40 = 0.18
                        matrix.Matrix41 = 0.18
                        matrix.Matrix42 = 0.18
                    attributes.SetColorMatrix(matrix)
                    graphics.DrawImage(
                        source_frame,
                        Rectangle(-96, -96, 192, 192),
                        0,
                        0,
                        192,
                        192,
                        GraphicsUnit.Pixel,
                        attributes,
                    )
                finally:
                    attributes.Dispose()
                    graphics.Dispose()
                return canvas

            def set_visual(
                frame_name: str,
                *,
                offset_x: float = 0.0,
                offset_y: float = 0.0,
                rotation_degrees: float = 0.0,
                scale: float = 1.0,
                opacity: float = 1.0,
            ) -> None:
                name = frame_name if frame_name in state["looks"] or frame_name in state["frames"] else "idle"
                if name != state.get("look_name"):
                    # A frame coming on shows one of its variants (picked now, or by pick_variant before a face
                    # change) from its first step.
                    if name in state["looks"] and state.get("picked") != name:
                        state["variant"][name] = random.randrange(len(state["looks"][name]))
                    state["picked"] = None
                    state["look_name"] = name
                    state["look_started"] = time.perf_counter()
                state["last_transform"] = {"offset_x": offset_x, "offset_y": offset_y,
                                           "rotation_degrees": rotation_degrees, "scale": scale, "opacity": opacity}
                resolved = current_key(name)
                signature = (
                    resolved,
                    round(float(offset_x), 2),
                    round(float(offset_y), 2),
                    round(float(rotation_degrees), 2),
                    round(float(scale), 3),
                    round(float(opacity), 2),
                )
                if state.get("current_transform") != signature:
                    render_cache = state["render_cache"]
                    rendered = render_cache.get(signature)
                    if rendered is None:
                        rendered = render_frame(
                            resolved,
                            offset_x,
                            offset_y,
                            rotation_degrees,
                            scale,
                            opacity,
                        )
                        if len(render_cache) >= int(state["render_cache_limit"]):
                            stale_key = next(
                                (
                                    key
                                    for key in render_cache
                                    if key != state.get("current_transform")
                                ),
                                None,
                            )
                            if stale_key is not None:
                                stale = render_cache.pop(stale_key)
                                try:
                                    stale.Dispose()
                                except Exception:
                                    pass
                        render_cache[signature] = rendered
                    picture.Image = rendered
                    state["rendered_image"] = rendered
                    state["current_transform"] = signature
                    state["alpha_surface"].present(rendered)
                state["current_frame"] = name
                state["current_frame_sha256"] = frame_hash(state, resolved)

            def current_key(name: str) -> str:
                """The drawn frame that shows name now: the step of its variant that is due (frames and moving GIFs
                run on their own clock; with reduced motion the first step stays)."""
                if name not in state["looks"]:
                    return name
                variant = ensure_drawn(state, name, state["variant"].get(name, 0))
                keys, durations = variant["keys"], variant["ms"]
                if len(keys) == 1 or bool(state.get("reduced_motion")):
                    return keys[0]
                elapsed = (time.perf_counter() - float(state["look_started"])) * 1000.0
                total = sum(durations) or 1
                if not variant.get("loop", True) and elapsed >= total:
                    return keys[-1]
                elapsed %= total
                for key, duration in zip(keys, durations):
                    if elapsed < duration:
                        return key
                    elapsed -= duration
                return keys[-1]

            def pick_variant(name: str) -> None:
                """Pick the variant a frame will come on with, before a face change needs to know its text."""
                if name in state["looks"] and name != state.get("look_name"):
                    state["variant"][name] = random.randrange(len(state["looks"][name]))
                    state["picked"] = name

            def face_text(frame_name: str) -> str | None:
                """The text face frame_name shows (its picked variant), or None when it shows a picture."""
                if frame_name.startswith("text:"):
                    return frame_name[len("text:"):]
                variants = state["looks"].get(frame_name) or state["looks"]["idle"]
                return variants[state["variant"].get(frame_name, 0) % len(variants)].get("text")

            def text_frame(text: str) -> str:
                """The frame that shows text (a step of an encoding animation), drawn the first time it is needed."""
                name = "text:" + text
                if name not in state["frames"]:
                    state["frames"][name] = draw_face(text)
                return name

            def schedule_auto_blink(*, preserve_existing: bool = False) -> None:
                if (
                    preserve_existing
                    and bool(auto_blink_timer.Enabled)
                    and state.get("auto_blink_due_ms") is not None
                ):
                    state["auto_blink_preserved_count"] += 1
                    return
                auto_blink_timer.Stop()
                state["auto_blink_due_ms"] = None
                if (
                    not bool(form.Visible)
                    or state.get("base_frame") != "idle"
                    or bool(state.get("animation_locked"))
                    or bool(state.get("reduced_motion"))
                    or bool(menu.Visible)
                ):
                    return
                due = random.randint(AUTO_BLINK_MIN_MS, AUTO_BLINK_MAX_MS)
                auto_blink_timer.Interval = due
                state["auto_blink_due_ms"] = due
                auto_blink_timer.Start()

            def finish_motion() -> None:
                animation_timer.Stop()
                state["text_plan"] = []
                completed_source = state.get("animation_source")
                state["animation_locked"] = False
                state["animation_source"] = None
                state["animation_completed_count"] += 1
                active_receipt = state.pop("active_presentation_receipt", None)
                state["active_presentation_signature"] = None
                if isinstance(active_receipt, dict):
                    state["enqueue_presentation_receipt"](
                        {**active_receipt, "event": "COMPLETED"}
                    )
                queued = state.get("presentation_queue") or []
                if completed_source == "auto":
                    restore_frame = str(
                        state.pop("auto_blink_restore_frame", None)
                        or state.get("base_frame")
                        or "idle"
                    )
                    queued_names = [
                        str(entry.get("animation") or "")
                        for entry in queued
                        if isinstance(entry, dict)
                    ]
                    plan = auto_blink_completion_plan(
                        animation_source="auto",
                        restore_frame=restore_frame,
                        queued_animation_names=queued_names,
                    )
                    low_priority = {"STATIC", "BLINK", "MESSAGE", "WORKING"}
                    urgent = [
                        entry
                        for entry in queued
                        if isinstance(entry, dict)
                        and (str(entry.get("animation") or "").upper() not in low_priority
                             or str(entry.get("receipt_payload", {}).get("delivery_id") or "").startswith("message:"))
                    ]
                    queued[:] = urgent
                    state["auto_blink_discarded_queue_count"] += int(
                        plan["discarded_queue_count"]
                    )
                    state["base_frame"] = str(plan["restore_frame"])
                    while queued:
                        entry = queued.pop(0)
                        if state["start_presentation_entry"](entry):
                            return
                    set_visual(str(plan["restore_frame"]))
                    schedule_auto_blink()
                    return
                # STATIC projections have no timer/completion callback. Drain
                # those entries here so a durable message behind them cannot
                # remain claimed forever, then get dropped by an idle blink.
                while queued:
                    entry = queued.pop(0)
                    if state["start_presentation_entry"](entry):
                        return
                set_visual(str(state.get("base_frame") or "idle"))
                schedule_auto_blink()

            def on_animation_tick(_sender, _event) -> None:
                elapsed_ms = (
                    int(state.get("animation_tick_index", 0))
                    * NATIVE_ANIMATION_FRAME_INTERVAL_MS
                )
                state["animation_tick_index"] = int(
                    state.get("animation_tick_index", 0)
                ) + 1
                sample = sample_motion(
                    str(state.get("animation_state") or "STATIC"),
                    elapsed_ms,
                    base_frame=str(state.get("base_frame") or "idle"),
                )
                frame = presentation_frame_name(
                    str(state.get("animation_state") or "STATIC"),
                    sample.frame,
                    done=sample.done,
                )
                if state["text_plan"] and not sample.done:
                    frame = state["text_plan"].pop(0)
                if bool(state.get("reduced_motion")):
                    # Keep the acknowledgement visible for its normal duration,
                    # without motion, then let finish_motion restore the base.
                    set_visual(frame)
                else:
                    set_visual(
                        frame,
                        offset_x=sample.offset_x,
                        offset_y=sample.offset_y,
                        rotation_degrees=sample.rotation_degrees,
                        scale=sample.scale,
                        opacity=sample.opacity,
                    )
                if sample.done:
                    finish_motion()

            def play_native_motion(
                motion_name: str,
                *,
                source_name: str = "presentation",
                base_frame: str | None = None,
            ) -> bool:
                normalized = str(motion_name).upper()
                if source_name == "user" and bool(state.get("animation_locked")):
                    return False
                animation_timer.Stop()
                auto_blink_timer.Stop()
                state["auto_blink_due_ms"] = None
                if base_frame is not None:
                    state["base_frame"] = base_frame
                state["animation_state"] = normalized
                state["animation_sequence"] = {
                    "BLINK": ["blink-open", "blink-closed", "blink-open", "blink-closed", "blink-open", str(state["base_frame"])],
                    "INTERACTION": ["interaction", str(state["base_frame"])],
                    "WAKE": ["interaction", str(state["base_frame"])],
                    "MESSAGE": ["message", str(state["base_frame"])],
                    "WORKING": ["working", "working"],
                    "ATTENTION": ["interaction", str(state["base_frame"])],
                    "SUCCESS": [
                        presentation_frame_name("SUCCESS", "success"),
                        str(state["base_frame"]),
                    ],
                    "ERROR": [
                        presentation_frame_name("ERROR", "idle"),
                        str(state["base_frame"]),
                    ],
                    "GARBLED": ["interaction", str(state["base_frame"])],
                }.get(normalized, [str(state["base_frame"])])
                reduced_expression = (
                    bool(state.get("reduced_motion"))
                    and presentation_frame_name(normalized, str(state["base_frame"]))
                    in {"save-success", "error"}
                )
                if normalized in {"STATIC", "DRAG", "SLEEP"} or (
                    bool(state.get("reduced_motion")) and not reduced_expression
                ):
                    static_frame = (
                        "drag" if normalized == "DRAG"
                        else "sleep" if normalized == "SLEEP"
                        else presentation_frame_name(
                            normalized, str(state["base_frame"])
                        )
                    )
                    state["animation_locked"] = False
                    state["animation_source"] = None
                    set_visual(static_frame)
                    schedule_auto_blink()
                    return False
                if normalized not in {"INTERACTION", "BLINK", "WAKE", "MESSAGE", "WORKING", "ATTENTION", "SUCCESS", "ERROR", "GARBLED"}:
                    state["animation_locked"] = False
                    state["animation_source"] = None
                    set_visual(str(state["base_frame"]))
                    schedule_auto_blink()
                    return False
                state["animation_locked"] = True
                state["animation_source"] = source_name
                state["animation_started_at"] = time.perf_counter()
                state["animation_tick_index"] = 1
                if normalized == "INTERACTION":
                    state["interaction_animation_count"] += 1
                if normalized == "BLINK" and source_name == "auto":
                    state["auto_blink_restore_frame"] = str(
                        state.get("base_frame") or "idle"
                    )
                    state["auto_blink_count"] += 1
                first = sample_motion(normalized, 0.0, base_frame=str(state["base_frame"]))
                target_frame = presentation_frame_name(normalized, first.frame, done=first.done)
                pick_variant(target_frame)
                # A new text face decodes in through an encoding animation, one text per tick
                # (face_change_texts); a picture just shows.
                shown_text = face_text(str(state.get("current_frame") or "idle"))
                target_text = face_text(target_frame)
                texts = () if reduced_expression or target_text is None else face_change_texts(
                    shown_text or "", target_text, normalized, int(state["face_change_count"]))
                if texts and normalized != "GARBLED":
                    state["face_change_count"] += 1
                state["text_plan"] = [text_frame(text) for text in texts]
                set_visual(
                    state["text_plan"].pop(0) if state["text_plan"] else target_frame,
                    offset_x=0.0 if reduced_expression else first.offset_x,
                    offset_y=0.0 if reduced_expression else first.offset_y,
                    rotation_degrees=0.0 if reduced_expression else first.rotation_degrees,
                    scale=1.0 if reduced_expression else first.scale,
                    opacity=1.0 if reduced_expression else first.opacity,
                )
                animation_timer.Start()
                if normalized == "SUCCESS" and source_name == "presentation":
                    state["last_success_animation_at"] = time.perf_counter()
                    state["terminal_animation_started_count"] += 1
                return True

            def start_presentation_entry(entry: dict[str, Any]) -> bool:
                state["presentation_reason_code"] = entry["reason_code"]
                state["reduced_motion"] = entry["reduced_motion"]
                state["last_presentation_signature"] = entry["signature"]
                started = play_native_motion(
                    entry["animation"],
                    source_name="presentation",
                    base_frame=entry["base_frame"],
                )
                event_name = "STARTED" if started else "STATIC"
                state["enqueue_presentation_receipt"](
                    {**entry["receipt_payload"], "event": event_name}
                )
                if started:
                    state["active_presentation_receipt"] = entry["receipt_payload"]
                    state["active_presentation_signature"] = entry["signature"]
                return started

            def on_auto_blink(_sender, _event) -> None:
                auto_blink_timer.Stop()
                state["auto_blink_due_ms"] = None
                play_native_motion("BLINK", source_name="auto")

            # Frames and moving GIFs of a picture pack step on their own clock, also between motions.
            look_timer = FormsTimer()
            look_timer.Interval = 40

            def on_look_tick(_sender, _event) -> None:
                name = state.get("look_name")
                if name in state["looks"] and current_key(name) != (state.get("current_transform") or (None,))[0]:
                    set_visual(name, **state["last_transform"])

            def sync_look_timer() -> None:
                if state["pictured"] and bool(form.Visible):
                    look_timer.Start()
                else:
                    look_timer.Stop()

            def reload_faces() -> None:
                """The pack in use changed (Settings › 表情包): draw the faces again and show the frame that showed."""
                old = list(state["frames"].values()) + list(state["render_cache"].values())
                state.update(build_faces())
                ensure_drawn(state, "idle", 0)
                state.update(look_name=None, picked=None, current_transform=None, render_cache={}, text_plan=[])
                state["input_mask_runs"] = build_input_mask_runs(state)
                apply_pet_window_region(state)
                set_visual(str(state.get("base_frame") or "idle"), **state["last_transform"])
                for image in {id(image): image for image in old}.values():
                    try:
                        image.Dispose()
                    except Exception:
                        pass
                sync_look_timer()

            api.attach_expression_pack_listener(lambda: form.BeginInvoke(Action(reload_faces)))
            look_timer.Tick += on_look_tick
            animation_timer.Tick += on_animation_tick
            auto_blink_timer.Tick += on_auto_blink
            state["look_timer"] = look_timer
            state["reload_faces"] = reload_faces
            state["animation_timer"] = animation_timer
            state["auto_blink_timer"] = auto_blink_timer
            state["set_frame"] = lambda frame_name: set_visual(frame_name)
            state["set_visual"] = set_visual
            state["play_native_motion"] = play_native_motion
            state["start_presentation_entry"] = start_presentation_entry
            state["schedule_auto_blink"] = schedule_auto_blink
            state["animation_tick_handler"] = on_animation_tick
            state["auto_blink_tick_handler"] = on_auto_blink

            def run_action(action_id: str) -> None:
                try:
                    receipt = api.assistant_shortcut({"action_id": action_id})
                    state["last_action"] = action_id
                    state["last_action_status"] = receipt.get("status")
                    if action_id == "OPEN_Desktop_MAIN":
                        state["primary_activation_count"] += 1
                        focus_receipt = receipt.get("main_window_focus") or {}
                        state["last_primary_status"] = focus_receipt.get("status")
                        state["last_primary_receipt"] = dict(focus_receipt)
                except Exception as error:
                    state["last_action"] = action_id
                    state["last_action_status"] = "ERROR:" + type(error).__name__

            def run_external_target(target: str) -> None:
                try:
                    receipt = api.assistant_launch_target({"target": target})
                    state["last_action"] = "EXTERNAL_SHORTCUT"
                    state["last_action_status"] = receipt.get("status")
                except Exception as error:
                    state["last_action"] = "EXTERNAL_SHORTCUT"
                    state["last_action_status"] = "ERROR:" + type(error).__name__

            def dispatch_action(action_id: str) -> None:
                worker = threading.Thread(target=run_action, args=(action_id,), daemon=True)
                worker.start()

            def dispatch_external_target(target: str) -> None:
                worker = threading.Thread(target=run_external_target, args=(target,), daemon=True)
                worker.start()

            action_specs = (
                ("打开 Memorive", "OPEN_Desktop_MAIN"),
                ("桌面助手设置", "OPEN_DESKTOP_ASSISTANT_SETTINGS"),
                ("暂时隐藏", "HIDE_DESKTOP_ASSISTANT"),
            )
            native_items: list[Any] = []
            fixed_open_label, fixed_open_action = action_specs[0]
            open_item = ToolStripMenuItem(fixed_open_label)
            open_item.Tag = fixed_open_action

            def on_open_click(_sender, _event) -> None:
                dispatch_action(fixed_open_action)

            open_item.Click += on_open_click
            state["handlers"].append(on_open_click)
            menu.Items.Add(open_item)
            native_items.append(open_item)

            first_separator = ToolStripSeparator()
            menu.Items.Add(first_separator)
            native_items.append(first_separator)

            external_items: list[Any] = []
            for slot_index in range(3):
                item = ToolStripMenuItem("")
                item.Name = f"DesktopAssistantShortcutSlot{slot_index + 1}"
                item.Visible = False

                def on_external_click(sender, _event) -> None:
                    selected_target = str(sender.Tag or "")
                    if selected_target:
                        dispatch_external_target(selected_target)

                item.Click += on_external_click
                state["handlers"].append(on_external_click)
                menu.Items.Add(item)
                native_items.append(item)
                external_items.append(item)

            shortcut_separator = ToolStripSeparator()
            shortcut_separator.Visible = False
            menu.Items.Add(shortcut_separator)
            native_items.append(shortcut_separator)

            for label, action_id in action_specs[1:]:
                item = ToolStripMenuItem(label)
                item.Tag = action_id

                def on_item_click(_sender, _event, selected: str = action_id) -> None:
                    dispatch_action(selected)

                item.Click += on_item_click
                state["handlers"].append(on_item_click)
                menu.Items.Add(item)
                native_items.append(item)
            state["items"] = native_items
            state["external_items"] = external_items

            def refresh_shortcut_items() -> None:
                try:
                    projection = api.call("assistant.preference_get", {})
                    preferences = projection.get("preferences", {})
                    entries = preferences.get("shortcut_entries", [])
                except Exception:
                    entries = []
                visible_count = 0
                for index, item in enumerate(external_items):
                    entry = entries[index] if index < len(entries) and isinstance(entries[index], dict) else {}
                    name = str(entry.get("name") or "").strip()
                    target = str(entry.get("target") or "").strip()
                    if not name or not target:
                        item.Visible = False
                        item.Tag = None
                        continue
                    try:
                        target_status = api.assistant_target_status(
                            {"target": target}
                        )
                        available = bool(target_status.get("available"))
                    except Exception:
                        available = False
                    item.Text = name
                    item.Tag = target
                    item.Enabled = available
                    item.ToolTipText = "" if available else "打开位置不可用"
                    item.Visible = True
                    visible_count += 1
                first_separator.Visible = True
                shortcut_separator.Visible = visible_count > 0

            def on_menu_opening(_sender, event) -> None:
                if bool(state.get("animation_locked")):
                    event.Cancel = True
                    return
                refresh_shortcut_items()

            def on_menu_opened(_sender, _event) -> None:
                state["menu_open_count"] += 1
                auto_blink_timer.Stop()
                state["auto_blink_due_ms"] = None

            def on_menu_closed(_sender, event) -> None:
                state["menu_close_count"] += 1
                state["menu_close_reasons"].append(str(event.CloseReason))
                schedule_auto_blink()

            menu.Opening += on_menu_opening
            menu.Opened += on_menu_opened
            menu.Closed += on_menu_closed
            state["handlers"].extend((on_menu_opening, on_menu_opened, on_menu_closed))

            def update_drag_position() -> None:
                drag = state.get("drag")
                if drag is None:
                    return
                cursor = Cursor.Position
                delta_x = int(cursor.X) - int(drag["cursor_x"])
                delta_y = int(cursor.Y) - int(drag["cursor_y"])
                if delta_x * delta_x + delta_y * delta_y >= 36:
                    drag["moved"] = True
                if not drag["moved"]:
                    return
                if garbled_playing():
                    interrupt_motion_for_drag()
                auto_blink_timer.Stop()
                state["animation_state"] = "DRAG"
                set_visual("drag")
                target_x = int(drag["form_x"]) + delta_x
                target_y = int(drag["form_y"]) + delta_y
                form.Left = target_x
                form.Top = target_y
                state["drag_move_count"] = int(state.get("drag_move_count", 0)) + 1
                state["last_drag_target"] = {"x": target_x, "y": target_y}

            def on_drag_tick(_sender, _event) -> None:
                update_drag_position()

            drag_timer.Tick += on_drag_tick
            state["drag_timer"] = drag_timer
            state["drag_tick_handler"] = on_drag_tick

            def interrupt_motion_for_drag() -> None:
                """User input owns the pet immediately; no stale motion may resume."""

                animation_timer.Stop()
                auto_blink_timer.Stop()
                state["auto_blink_due_ms"] = None
                interrupted: list[dict[str, Any]] = []
                active_receipt = state.pop("active_presentation_receipt", None)
                if isinstance(active_receipt, dict):
                    interrupted.append(active_receipt)
                for entry in list(state.get("presentation_queue") or []):
                    if isinstance(entry, dict) and isinstance(
                        entry.get("receipt_payload"), dict
                    ):
                        interrupted.append(entry["receipt_payload"])
                state["presentation_queue"].clear()
                state["active_presentation_signature"] = None
                state["animation_locked"] = False
                state["animation_source"] = None
                state["interrupted_presentation_count"] += len(interrupted)
                for receipt in interrupted:
                    state["enqueue_presentation_receipt"](
                        {**receipt, "event": "INTERRUPTED"}
                    )
                set_visual(str(state.get("base_frame") or "idle"))

            state["interrupt_motion_for_drag"] = interrupt_motion_for_drag

            def garbled_playing() -> bool:
                # EASTER EGG (彩蛋): clicks leave the garbled face playing; a drag still interrupts it.
                return bool(state.get("animation_locked")) and state.get("animation_state") == "GARBLED"

            def on_mouse_down(_sender, event) -> None:
                if event.Button != MouseButtons.Left:
                    return
                if not garbled_playing():
                    interrupt_motion_for_drag()
                cursor = Cursor.Position
                state["drag"] = {
                    "cursor_x": int(cursor.X), "cursor_y": int(cursor.Y),
                    "form_x": int(form.Left), "form_y": int(form.Top),
                    "moved": False,
                }
                picture.Cursor = Cursors.SizeAll
                picture.Capture = True
                drag_timer.Start()

            def on_mouse_move(_sender, event) -> None:
                update_drag_position()

            def finish_drag(*, activate_if_click: bool) -> None:
                drag = state.get("drag")
                if drag is None:
                    return
                drag_timer.Stop()
                update_drag_position()
                state["drag"] = None
                picture.Capture = False
                picture.Cursor = Cursors.Hand
                if not drag["moved"] and activate_if_click:
                    # EASTER EGG (彩蛋), intentional: five clicks within three seconds show the face garbled
                    # (GARBLED in assistant_native_motion.py). The garbled text is not an encoding bug.
                    now = time.perf_counter()
                    clicks = [moment for moment in state["recent_clicks"] if now - moment < 3.0] + [now]
                    state["recent_clicks"] = [] if len(clicks) >= 5 else clicks
                    if len(clicks) >= 5:
                        play_native_motion("GARBLED", source_name="easter-egg")
                    elif not garbled_playing():
                        play_native_motion("INTERACTION", source_name="user")
                    dispatch_action("OPEN_Desktop_MAIN")
                    return
                if not drag["moved"] and garbled_playing():
                    return
                state["animation_state"] = "STATIC"
                set_visual(str(state.get("base_frame") or "idle"))
                schedule_auto_blink()
                target = {
                    "x": int(form.Left),
                    "y": int(form.Top),
                    "persist": True,
                }

                def persist_move() -> None:
                    try:
                        api.assistant_move_window(target)
                        state["last_action"] = "PERSIST_PLACEMENT"
                        state["last_action_status"] = "PASS"
                    except Exception as error:
                        state["last_action"] = "PERSIST_PLACEMENT"
                        state["last_action_status"] = "ERROR:" + type(error).__name__

                threading.Thread(target=persist_move, daemon=True).start()

            def on_mouse_up(_sender, event) -> None:
                if event.Button != MouseButtons.Left:
                    return
                finish_drag(activate_if_click=True)

            def on_capture_changed(_sender, _event) -> None:
                if state.get("drag") is not None and not bool(picture.Capture):
                    finish_drag(activate_if_click=False)

            picture.MouseDown += on_mouse_down
            picture.MouseMove += on_mouse_move
            picture.MouseUp += on_mouse_up
            picture.MouseCaptureChanged += on_capture_changed
            picture.ContextMenuStrip = menu
            state["handlers"].extend(
                (on_mouse_down, on_mouse_move, on_mouse_up, on_capture_changed)
            )

            def on_resize(_sender, _event) -> None:
                place_overlay(picture, state)

            # Client metrics settle after the outer Resize event during
            # initial chrome/DPI adjustment.
            form.ClientSizeChanged += on_resize
            state["handlers"].append(on_resize)

            def on_visible_changed(_sender, _event) -> None:
                if bool(form.Visible):
                    picture.Visible = True
                    picture.Enabled = True
                    picture.BringToFront()
                    if state.get("rendered_image") is not None:
                        state["alpha_surface"].present(state["rendered_image"])
                    schedule_auto_blink()
                    sync_look_timer()
                else:
                    animation_timer.Stop()
                    auto_blink_timer.Stop()
                    look_timer.Stop()
                    drag_timer.Stop()
                    state["drag"] = None
                    picture.Capture = False
                    state["animation_locked"] = False
                    state["animation_source"] = None
                    state["auto_blink_due_ms"] = None

            form.VisibleChanged += on_visible_changed
            state["handlers"].append(on_visible_changed)

            def on_disposed(_sender, _event) -> None:
                state["alpha_surface"].dispose()
                try:
                    animation_timer.Stop()
                    animation_timer.Tick -= on_animation_tick
                    animation_timer.Dispose()
                except Exception:
                    pass
                try:
                    look_timer.Stop()
                    look_timer.Tick -= on_look_tick
                    look_timer.Dispose()
                except Exception:
                    pass
                try:
                    auto_blink_timer.Stop()
                    auto_blink_timer.Tick -= on_auto_blink
                    auto_blink_timer.Dispose()
                except Exception:
                    pass
                try:
                    drag_timer.Stop()
                    drag_timer.Tick -= on_drag_tick
                    drag_timer.Dispose()
                except Exception:
                    pass
                try:
                    receipt_queue.put_nowait(None)
                except Exception:
                    pass
                disposed_images: set[int] = set()
                for rendered in state.get("render_cache", {}).values():
                    try:
                        identity = id(rendered)
                        if identity not in disposed_images:
                            rendered.Dispose()
                            disposed_images.add(identity)
                    except Exception:
                        pass
                state["render_cache"].clear()
                state["rendered_image"] = None
                window_region = state.get("window_region")
                if window_region is not None:
                    try:
                        window_region.Dispose()
                    except Exception:
                        pass
                for frame in state.get("frames", {}).values():
                    try:
                        frame.Dispose()
                    except Exception:
                        pass

            form.Disposed += on_disposed
            state["handlers"].append(on_disposed)
            form.Controls.Add(picture)
            place_overlay(picture, state)
            set_visual("idle")
            sync_look_timer()
            _ASSISTANT_NATIVE_OVERLAYS[form_handle] = state
        else:
            place_overlay(existing["picture"], existing)

    form.Invoke(Action(configure))
    if reveal:
        window.show()

    def schedule_assistant_auto_blink() -> None:
        overlay = _ASSISTANT_NATIVE_OVERLAYS.get(int(form.Handle.ToInt64()))
        if overlay is not None:
            overlay["schedule_auto_blink"]()

    form.Invoke(Action(schedule_assistant_auto_blink))


def apply_assistant_native_presentation(
    window: webview.Window, presentation: dict[str, Any]
) -> dict[str, Any]:
    import clr
    clr.AddReference("System.Windows.Forms")
    from System import Action

    if not isinstance(presentation, dict):
        raise ValueError("ASSISTANT_NATIVE_PRESENTATION_INVALID")
    animation = str(presentation.get("animation_state", "STATIC"))
    reason_code = str(presentation.get("reason_code", ""))
    locator = str(presentation.get("locator") or "") or None
    delivery_id = str(presentation.get("delivery_id") or "") or None
    reduced_motion = bool(presentation.get("reduced_motion"))
    base_frame = base_frame_for_presentation(animation, reason_code)
    signature = (
        delivery_id,
        locator,
        animation,
        reason_code,
        reduced_motion,
        base_frame,
    )
    form = window.native
    form_handle = int(form.Handle.ToInt64())
    overlay_snapshot = _ASSISTANT_NATIVE_OVERLAYS.get(form_handle)
    if overlay_snapshot is None:
        raise RuntimeError("ASSISTANT_NATIVE_OVERLAY_NOT_READY")
    receipt_api = overlay_snapshot["api"]
    holder: dict[str, Any] = {}
    durable_claim_status = "NOT_REQUIRED"
    durably_consumed = False
    if delivery_id is not None:
        try:
            claim = receipt_api.claim_assistant_presentation_delivery(
                {
                    "locator": locator,
                    "reason_code": reason_code,
                    "animation_state": animation.upper(),
                    "delivery_id": delivery_id,
                    "reduced_motion": reduced_motion,
                }
            )
            durable_claim_status = str(claim.get("status") or "INVALID")
            durably_consumed = claim.get("already_consumed") is True
        except Exception as error:
            # Do not animate a durable transition when exactly-once ownership
            # cannot be established. This I/O deliberately stays off the UI
            # thread shared by the pet and the main Memorive window.
            durable_claim_status = "BLOCKED:" + type(error).__name__
            durably_consumed = True

    def apply() -> None:
        overlay = _ASSISTANT_NATIVE_OVERLAYS.get(form_handle)
        if overlay is None:
            raise RuntimeError("ASSISTANT_NATIVE_OVERLAY_NOT_READY")
        timer = overlay["animation_timer"]
        overlay["presentation_apply_count"] += 1
        queued_signatures = {
            entry.get("signature")
            for entry in overlay.get("presentation_queue", [])
            if isinstance(entry, dict)
        }
        repeated = (
            durably_consumed
            or overlay.get("active_presentation_signature") == signature
            or signature in queued_signatures
            or overlay.get("last_presentation_signature") == signature
        )
        started = False
        queued = False
        receipt_payload = {
            "locator": locator,
            "reason_code": reason_code,
            "animation_state": animation.upper(),
            "delivery_id": delivery_id,
            "reduced_motion": reduced_motion,
            "deduplicated": repeated,
            "single_shot_started": False,
        }
        now_monotonic = time.perf_counter()
        reliable_message = bool(delivery_id and delivery_id.startswith("message:"))
        drag_preempted = bool(overlay.get("drag")) and not repeated and not reliable_message
        success_in_flight = (
            bool(overlay.get("animation_locked"))
            and str(overlay.get("animation_state") or "").upper() == "SUCCESS"
        ) or any(
            isinstance(entry, dict)
            and str(entry.get("animation") or "").upper() == "SUCCESS"
            for entry in overlay.get("presentation_queue", [])
        )
        terminal_coalesced = bool(
            not repeated
            and not drag_preempted
            and animation.upper() == "SUCCESS"
            and (
                success_in_flight
                or (
                    float(overlay.get("last_success_animation_at") or 0.0) > 0.0
                    and (
                        now_monotonic
                        - float(overlay.get("last_success_animation_at") or 0.0)
                    )
                    * 1000.0
                    <= TERMINAL_ANIMATION_COALESCE_MS
                )
            )
        )
        blink_suppressed = not reliable_message and not repeated and not drag_preempted and not terminal_coalesced and should_suppress_presentation_during_auto_blink(
            animation_locked=bool(overlay.get("animation_locked")),
            animation_source=overlay.get("animation_source"),
            animation=animation,
        )
        if drag_preempted:
            overlay["presentation_reason_code"] = reason_code
            overlay["last_presentation_signature"] = signature
            overlay["interrupted_presentation_count"] += 1
        elif terminal_coalesced:
            overlay["presentation_reason_code"] = reason_code
            overlay["last_presentation_signature"] = signature
            overlay["coalesced_terminal_count"] += 1
        elif blink_suppressed:
            overlay["presentation_reason_code"] = reason_code
            overlay["last_presentation_signature"] = signature
        elif not repeated and (bool(overlay.get("animation_locked")) or (reliable_message and bool(overlay.get("drag")))):
            queued = True
            queued_payload = {**receipt_payload, "single_shot_started": True}
            overlay["presentation_queue"].append({
                "signature": signature,
                "animation": animation,
                "reason_code": reason_code,
                "reduced_motion": reduced_motion,
                "base_frame": base_frame,
                "receipt_payload": queued_payload,
            })
            overlay["queued_presentation_count"] += 1
        elif not repeated:
            overlay["presentation_reason_code"] = reason_code
            overlay["reduced_motion"] = reduced_motion
            overlay["last_presentation_signature"] = signature
            started = overlay["play_native_motion"](
                animation,
                source_name="presentation",
                base_frame=base_frame,
            )
            receipt_payload["single_shot_started"] = bool(started)
            if started:
                overlay["active_presentation_signature"] = signature
        elif not bool(overlay.get("animation_locked")):
            overlay["base_frame"] = base_frame
            overlay["set_frame"](base_frame)
            # The HTML authority refreshes its projection every three seconds,
            # while its idle blink deadline is 8-18 seconds. Preserve an
            # already-running deadline so repeated identical projections
            # cannot postpone blinking forever.
            overlay["schedule_auto_blink"](preserve_existing=True)
        receipt_event = (
            "DEDUPLICATED" if repeated
            else "INTERRUPTED" if drag_preempted
            else "COALESCED" if terminal_coalesced
            else "BLINK_QUEUE_SUPPRESSED" if blink_suppressed
            else "QUEUED" if queued
            else "STARTED" if started
            else "STATIC"
        )
        if started:
            overlay["active_presentation_receipt"] = receipt_payload
        holder["_receipt_payload"] = {**receipt_payload, "event": receipt_event}
        holder.update({
            "animation_state": animation,
            "current_frame": overlay["current_frame"],
            "sequence": list(overlay.get("animation_sequence") or [base_frame]),
            "base_frame": overlay["base_frame"],
            "single_shot_started": bool(started) and bool(timer.Enabled),
            "queued": queued,
            "terminal_coalesced": terminal_coalesced,
            "drag_preempted": drag_preempted,
            "blink_queue_suppressed": blink_suppressed,
            "queue_depth": len(overlay.get("presentation_queue", [])),
            "deduplicated": repeated,
            "presentation_apply_count": int(overlay["presentation_apply_count"]),
            "reason_code": overlay["presentation_reason_code"],
            "locator": locator,
            "durable_claim_status": durable_claim_status,
            "timer_enabled": bool(timer.Enabled),
            "motion_contract": public_motion_contract(),
        })

    form.Invoke(Action(apply))
    receipt_payload = holder.pop("_receipt_payload", None)
    receipt_status = "NOT_RECORDED"
    if isinstance(receipt_payload, dict):
        try:
            receipt_api.record_assistant_presentation_receipt(receipt_payload)
            receipt_status = "PASS"
        except Exception as error:
            receipt_status = "WARNING:" + type(error).__name__
    holder["durable_receipt_status"] = receipt_status
    return {"schema_version": "DesktopAssistantNativePresentationReceipt-v1", **holder, "status": "PASS"}
