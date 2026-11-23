"""How the self-check looks at the desk assistant's window, clicks it, drags it and photographs it.

The physical click and drag go through the real Windows pointer: they move the mouse.
"""
from __future__ import annotations

import ctypes
import json
import os
import tempfile
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from app_files import sha256_file
from desk_assistant.window import _ASSISTANT_NATIVE_OVERLAYS
from webview_startup import _windows_short_existing_path

if TYPE_CHECKING:
    import webview


def inspect_assistant_native(window: webview.Window, pet_probe: dict[str, Any]) -> dict[str, Any]:
    import clr
    clr.AddReference("System.Windows.Forms")
    from System import Action
    from ctypes import wintypes

    class Point(ctypes.Structure):
        _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

    class Rect(ctypes.Structure):
        _fields_ = [
            ("left", wintypes.LONG),
            ("top", wintypes.LONG),
            ("right", wintypes.LONG),
            ("bottom", wintypes.LONG),
        ]

    form = window.native
    holder: dict[str, Any] = {}

    def inspect() -> None:
        viewport = pet_probe.get("viewport_size_css") or {}
        viewport_width = float(viewport.get("width") or 0)
        viewport_height = float(viewport.get("height") or 0)
        if viewport_width <= 0 or viewport_height <= 0:
            raise RuntimeError("ASSISTANT_VIEWPORT_PROBE_INVALID")
        scale_x = float(form.ClientSize.Width) / viewport_width
        scale_y = float(form.ClientSize.Height) / viewport_height
        user32 = ctypes.windll.user32
        user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(Point)]
        user32.ClientToScreen.restype = wintypes.BOOL
        user32.WindowFromPoint.argtypes = [Point]
        user32.WindowFromPoint.restype = wintypes.HWND
        user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        user32.GetAncestor.restype = wintypes.HWND
        user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.GetWindowLongW.restype = ctypes.c_long
        form_handle = int(form.Handle.ToInt64())
        overlay = _ASSISTANT_NATIVE_OVERLAYS.get(form_handle)
        picture = overlay.get("picture") if overlay else None
        menu = overlay.get("menu") if overlay else None
        if picture is None:
            raise RuntimeError("ASSISTANT_NATIVE_OVERLAY_NOT_READY")
        # The final renderer is the native PictureBox, not the clipped legacy
        # HTML anchor. Probe its real centre so hit testing follows the same
        # surface the user clicks and drags.
        point = Point(
            int(picture.Left) + max(1, int(picture.Width) // 2),
            int(picture.Top) + max(1, int(picture.Height) // 2),
        )
        if not user32.ClientToScreen(form_handle, ctypes.byref(point)):
            raise RuntimeError("ASSISTANT_HIT_POINT_CONVERSION_FAILED")
        hit_window = user32.WindowFromPoint(point)
        hit_root = user32.GetAncestor(hit_window, 2) if hit_window else 0
        corner = Point(1, 1)
        if not user32.ClientToScreen(form_handle, ctypes.byref(corner)):
            raise RuntimeError("ASSISTANT_CORNER_POINT_CONVERSION_FAILED")
        corner_window = user32.WindowFromPoint(corner)
        corner_root = user32.GetAncestor(corner_window, 2) if corner_window else 0
        gdi32 = ctypes.windll.gdi32
        gdi32.CreateRectRgn.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int]
        gdi32.CreateRectRgn.restype = wintypes.HANDLE
        gdi32.GetRgnBox.argtypes = [wintypes.HANDLE, ctypes.POINTER(Rect)]
        gdi32.GetRgnBox.restype = ctypes.c_int
        gdi32.DeleteObject.argtypes = [wintypes.HANDLE]
        gdi32.DeleteObject.restype = wintypes.BOOL
        user32.GetWindowRgn.argtypes = [wintypes.HWND, wintypes.HANDLE]
        user32.GetWindowRgn.restype = ctypes.c_int
        native_region = gdi32.CreateRectRgn(0, 0, 0, 0)
        region_type = 0
        region_box = Rect()
        try:
            if native_region:
                region_type = int(user32.GetWindowRgn(form_handle, native_region))
                if region_type:
                    gdi32.GetRgnBox(native_region, ctypes.byref(region_box))
        finally:
            if native_region:
                gdi32.DeleteObject(native_region)
        extended_style = int(user32.GetWindowLongW(form_handle, -20))
        holder.update({
            "transparent_requested": bool(window.transparent),
            "form_border_style": str(form.FormBorderStyle),
            "show_in_taskbar": bool(form.ShowInTaskbar),
            "topmost": bool(form.TopMost),
            "allow_transparency": bool(form.AllowTransparency),
            "opacity": float(form.Opacity),
            "visible": bool(form.Visible),
            "back_color_argb": int(form.BackColor.ToArgb()),
            "transparency_key_argb": int(form.TransparencyKey.ToArgb()),
            "transparency_key_is_empty": bool(form.TransparencyKey.IsEmpty),
            "transparency_key_matches_back_color": (
                int(form.TransparencyKey.ToArgb()) == int(form.BackColor.ToArgb())
            ),
            "chroma_key_rgb": {
                "r": int(form.TransparencyKey.R),
                "g": int(form.TransparencyKey.G),
                "b": int(form.TransparencyKey.B),
            },
            "webview_background_argb": int(form.webview.DefaultBackgroundColor.ToArgb()),
            "webview_background_alpha": int(form.webview.DefaultBackgroundColor.A),
            "webview_child_visible": bool(form.webview.Visible),
            "webview_child_enabled": bool(form.webview.Enabled),
            "extended_style": extended_style,
            "layered_window": bool(extended_style & 0x00080000),
            "per_pixel_alpha": bool(overlay and overlay.get("alpha_surface") and overlay["alpha_surface"].updates > 0),
            "no_activate_window": bool(extended_style & 0x08000000),
            "pet_hit_point_screen": {"x": point.x, "y": point.y},
            "client_to_css_scale": {"x": scale_x, "y": scale_y},
            "hit_window_handle": int(hit_window or 0),
            "hit_root_handle": int(hit_root or 0),
            "form_handle": form_handle,
            "pet_hit_test_targets_assistant": int(hit_root or 0) == form_handle,
            "form_client_size": {
                "width": int(form.ClientSize.Width),
                "height": int(form.ClientSize.Height),
            },
            "pet_surface_bounds": {
                "left": int(picture.Left) if picture is not None else -1,
                "top": int(picture.Top) if picture is not None else -1,
                "width": int(picture.Width) if picture is not None else 0,
                "height": int(picture.Height) if picture is not None else 0,
            },
            "host_matches_pet_surface": bool(
                picture is not None
                and int(picture.Left) == 0
                and int(picture.Top) == 0
                and int(picture.Width) == int(form.ClientSize.Width)
                and int(picture.Height) == int(form.ClientSize.Height)
            ),
            "window_region_type": region_type,
            "window_region_complex": region_type == 3,
            "window_region_bounds": {
                "left": int(region_box.left),
                "top": int(region_box.top),
                "right": int(region_box.right),
                "bottom": int(region_box.bottom),
            },
            "transparent_corner_hit_root": int(corner_root or 0),
            "transparent_corner_not_assistant": int(corner_root or 0) != form_handle,
            "native_pet_overlay_ready": bool(
                picture is not None and picture.Visible and picture.Image is not None
            ),
            "native_pet_overlay_handle": int(picture.Handle.ToInt64()) if picture is not None else 0,
            "pet_hit_window_is_native_overlay": bool(
                picture is not None and int(hit_window or 0) == int(picture.Handle.ToInt64())
            ),
            "native_context_menu_attached": bool(
                picture is not None and menu is not None
                and picture.ContextMenuStrip is not None
                and str(picture.ContextMenuStrip.Name) == str(menu.Name)
            ),
            "native_context_menu_auto_close": bool(menu.AutoClose) if menu is not None else False,
            "native_animation_state": overlay.get("animation_state") if overlay else None,
            "native_current_frame": overlay.get("current_frame") if overlay else None,
            "current_frame_sha256": overlay.get("current_frame_sha256") if overlay else None,
            "frame_sha256s": dict(overlay.get("frame_sha256s") or {}) if overlay else {},
            "native_animation_timer_enabled": bool(overlay["animation_timer"].Enabled) if overlay else False,
            "native_animation_frame_interval_ms": int(overlay["animation_timer"].Interval) if overlay else 0,
            "native_animation_locked": bool(overlay.get("animation_locked")) if overlay else False,
            "native_base_frame": overlay.get("base_frame") if overlay else None,
            "native_interaction_animation_count": int(overlay.get("interaction_animation_count", 0)) if overlay else 0,
            "native_animation_completed_count": int(overlay.get("animation_completed_count", 0)) if overlay else 0,
            "native_auto_blink_count": int(overlay.get("auto_blink_count", 0)) if overlay else 0,
            "native_auto_blink_due_ms": overlay.get("auto_blink_due_ms") if overlay else None,
            "native_auto_blink_preserved_count": int(overlay.get("auto_blink_preserved_count", 0)) if overlay else 0,
            "native_drag_active": bool(overlay.get("drag")) if overlay else False,
            "native_drag_timer_enabled": bool(overlay["drag_timer"].Enabled) if overlay else False,
            "native_drag_move_count": int(overlay.get("drag_move_count", 0)) if overlay else 0,
            "native_last_drag_target": dict(overlay.get("last_drag_target") or {}) if overlay else {},
            "native_presentation_apply_count": int(overlay.get("presentation_apply_count", 0)) if overlay else 0,
            "native_presentation_reason_code": overlay.get("presentation_reason_code") if overlay else None,
            "native_render_cache_count": len(overlay.get("render_cache") or {}) if overlay else 0,
            "native_render_cache_limit": int(overlay.get("render_cache_limit", 0)) if overlay else 0,
            "native_terminal_animation_started_count": int(overlay.get("terminal_animation_started_count", 0)) if overlay else 0,
            "native_coalesced_terminal_count": int(overlay.get("coalesced_terminal_count", 0)) if overlay else 0,
            "native_interrupted_presentation_count": int(overlay.get("interrupted_presentation_count", 0)) if overlay else 0,
        })

    form.Invoke(Action(inspect))
    return holder


def inspect_assistant_visibility(window: webview.Window) -> dict[str, Any]:
    import clr
    clr.AddReference("System.Windows.Forms")
    from System import Action

    form = window.native
    holder: dict[str, Any] = {}

    def inspect() -> None:
        holder.update({
            "visible": bool(form.Visible),
            "left": int(form.Left),
            "top": int(form.Top),
            "width": int(form.Width),
            "height": int(form.Height),
            "form_handle": int(form.Handle.ToInt64()),
        })

    form.Invoke(Action(inspect))
    return holder


def open_assistant_native_menu(window: webview.Window) -> dict[str, Any]:
    import clr
    clr.AddReference("System.Windows.Forms")
    clr.AddReference("System.Drawing")
    from System import Action
    from System.Drawing import Point, Rectangle, Size
    from System.Windows.Forms import Screen, ToolStripItemPlacement

    form = window.native
    holder: dict[str, Any] = {}

    def show_and_inspect() -> None:
        form_handle = int(form.Handle.ToInt64())
        overlay = _ASSISTANT_NATIVE_OVERLAYS.get(form_handle)
        if overlay is None:
            raise RuntimeError("ASSISTANT_NATIVE_OVERLAY_NOT_READY")
        picture = overlay["picture"]
        menu = overlay["menu"]
        menu.Show(picture, Point(max(1, picture.Width // 2), max(1, picture.Height // 2)))
        menu.Update()
        bounds = menu.Bounds
        working = Screen.FromRectangle(
            Rectangle(bounds.Left, bounds.Top, bounds.Width, bounds.Height)
        ).WorkingArea
        action_items = [
            item for item in menu.Items
            if item.Tag is not None and str(item.Tag)
        ]
        preferred = menu.GetPreferredSize(Size.Empty)
        holder.update({
            "opened": bool(menu.Visible),
            "auto_close": bool(menu.AutoClose),
            "context_menu_attached": bool(
                picture.ContextMenuStrip is not None
                and str(picture.ContextMenuStrip.Name) == str(menu.Name)
            ),
            "bounds": {
                "left": int(bounds.Left), "top": int(bounds.Top),
                "width": int(bounds.Width), "height": int(bounds.Height),
                "right": int(bounds.Right), "bottom": int(bounds.Bottom),
            },
            "working_area": {
                "left": int(working.Left), "top": int(working.Top),
                "right": int(working.Right), "bottom": int(working.Bottom),
            },
            "fully_within_working_area": (
                bounds.Left >= working.Left and bounds.Top >= working.Top
                and bounds.Right <= working.Right and bounds.Bottom <= working.Bottom
            ),
            "preferred_size": {
                "width": int(preferred.Width), "height": int(preferred.Height),
            },
            "content_fully_visible": bool(
                preferred.Width <= bounds.Width and preferred.Height <= bounds.Height
                and all(
                    item.Available and item.Placement == ToolStripItemPlacement.Main
                    for item in menu.Items
                    if item.Visible
                )
            ),
            "visible_action_count": sum(bool(item.Visible) for item in action_items),
            "visible_actions": [str(item.Tag) for item in action_items if item.Visible],
            "visible_labels": [str(item.Text) for item in action_items if item.Visible],
            "menu_open_count": int(overlay["menu_open_count"]),
            "menu_close_count": int(overlay["menu_close_count"]),
            "menu_close_reasons": list(overlay["menu_close_reasons"]),
        })

    form.Invoke(Action(show_and_inspect))
    return holder


def close_assistant_native_menu(window: webview.Window, reason: str) -> dict[str, Any]:
    import clr
    clr.AddReference("System.Windows.Forms")
    from System import Action
    from System.Windows.Forms import ToolStripDropDownCloseReason

    reasons = {
        "outside-pointer": ToolStripDropDownCloseReason.AppClicked,
        "escape": ToolStripDropDownCloseReason.Keyboard,
        "programmatic": ToolStripDropDownCloseReason.CloseCalled,
    }
    if reason not in reasons:
        raise ValueError("ASSISTANT_NATIVE_MENU_CLOSE_REASON_INVALID")
    form = window.native
    holder: dict[str, Any] = {}

    def close_and_inspect() -> None:
        form_handle = int(form.Handle.ToInt64())
        overlay = _ASSISTANT_NATIVE_OVERLAYS.get(form_handle)
        if overlay is None:
            raise RuntimeError("ASSISTANT_NATIVE_OVERLAY_NOT_READY")
        menu = overlay["menu"]
        menu.Close(reasons[reason])
        holder.update({
            "reason_requested": reason,
            "closed": not bool(menu.Visible),
            "menu_open_count": int(overlay["menu_open_count"]),
            "menu_close_count": int(overlay["menu_close_count"]),
            "menu_close_reasons": list(overlay["menu_close_reasons"]),
        })

    form.Invoke(Action(close_and_inspect))
    return holder


def inspect_assistant_native_interaction(window: webview.Window) -> dict[str, Any]:
    import clr
    clr.AddReference("System.Windows.Forms")
    from System import Action

    form = window.native
    holder: dict[str, Any] = {}

    def inspect() -> None:
        overlay = _ASSISTANT_NATIVE_OVERLAYS.get(int(form.Handle.ToInt64()))
        if overlay is None:
            raise RuntimeError("ASSISTANT_NATIVE_OVERLAY_NOT_READY")
        picture = overlay["picture"]
        holder.update({
            "primary_activation_count": int(overlay["primary_activation_count"]),
            "last_primary_status": overlay["last_primary_status"],
            "last_primary_receipt": overlay["last_primary_receipt"],
            "last_action": overlay["last_action"],
            "last_action_status": overlay["last_action_status"],
            "form_left": int(form.Left),
            "form_top": int(form.Top),
            "picture_left": int(picture.Left),
            "picture_top": int(picture.Top),
            "picture_width": int(picture.Width),
            "picture_height": int(picture.Height),
            "visible_screen_bounds": {
                "left": int(form.Left) + int(picture.Left),
                "top": int(form.Top) + int(picture.Top),
                "right": int(form.Left) + int(picture.Left) + int(picture.Width),
                "bottom": int(form.Top) + int(picture.Top) + int(picture.Height),
            },
            "drag_active": bool(overlay.get("drag")),
            "drag_timer_enabled": bool(overlay["drag_timer"].Enabled),
            "drag_move_count": int(overlay.get("drag_move_count", 0)),
            "last_drag_target": dict(overlay.get("last_drag_target") or {}),
            "picture_handle": int(picture.Handle.ToInt64()),
            "picture_visible": bool(picture.Visible),
            "picture_enabled": bool(picture.Enabled),
            "animation_state": overlay["animation_state"],
            "current_frame": overlay["current_frame"],
            "current_frame_sha256": overlay["current_frame_sha256"],
            "frame_sha256s": dict(overlay["frame_sha256s"]),
            "base_frame": overlay["base_frame"],
            "animation_locked": bool(overlay.get("animation_locked")),
            "interaction_animation_count": int(overlay.get("interaction_animation_count", 0)),
            "animation_completed_count": int(overlay.get("animation_completed_count", 0)),
            "auto_blink_count": int(overlay.get("auto_blink_count", 0)),
            "auto_blink_due_ms": overlay.get("auto_blink_due_ms"),
            "auto_blink_timer_enabled": bool(overlay["auto_blink_timer"].Enabled),
            "auto_blink_preserved_count": int(overlay.get("auto_blink_preserved_count", 0)),
            "presentation_apply_count": int(overlay["presentation_apply_count"]),
            "render_cache_count": len(overlay.get("render_cache") or {}),
            "render_cache_limit": int(overlay.get("render_cache_limit", 0)),
            "terminal_animation_started_count": int(overlay.get("terminal_animation_started_count", 0)),
            "coalesced_terminal_count": int(overlay.get("coalesced_terminal_count", 0)),
            "interrupted_presentation_count": int(overlay.get("interrupted_presentation_count", 0)),
            "receipt_record_error_count": int(overlay.get("receipt_record_error_count", 0)),
        })

    form.Invoke(Action(inspect))
    return holder


def invoke_assistant_native_auto_blink(window: webview.Window) -> dict[str, Any]:
    """Exercise the exact WinForms timer callback without waiting up to 18 seconds."""
    import clr
    clr.AddReference("System.Windows.Forms")
    from System import Action

    form = window.native
    holder: dict[str, Any] = {}

    def invoke() -> None:
        overlay = _ASSISTANT_NATIVE_OVERLAYS.get(int(form.Handle.ToInt64()))
        if overlay is None:
            raise RuntimeError("ASSISTANT_NATIVE_OVERLAY_NOT_READY")
        before_count = int(overlay.get("auto_blink_count", 0))
        due_before = overlay.get("auto_blink_due_ms")
        overlay["auto_blink_tick_handler"](None, None)
        holder.update({
            "due_before_ms": due_before,
            "auto_blink_count_before": before_count,
            "auto_blink_count_after": int(overlay.get("auto_blink_count", 0)),
            "animation_state": overlay.get("animation_state"),
            "animation_locked": bool(overlay.get("animation_locked")),
            "current_frame": overlay.get("current_frame"),
            "current_frame_sha256": overlay.get("current_frame_sha256"),
        })

    form.Invoke(Action(invoke))
    return {
        "schema_version": "DesktopAssistantNativeAutoBlinkTriggerReceipt-v1",
        **holder,
        "status": "PASS",
    }


def invoke_assistant_native_primary_click(window: webview.Window) -> dict[str, Any]:
    from ctypes import wintypes

    ready_deadline = time.monotonic() + 4.0
    before = inspect_assistant_native_interaction(window)
    while before["animation_locked"] and time.monotonic() < ready_deadline:
        time.sleep(0.05)
        before = inspect_assistant_native_interaction(window)
    if before["animation_locked"]:
        raise RuntimeError("ASSISTANT_NATIVE_PRIMARY_CLICK_LOCKED")
    handle = int(before["picture_handle"])
    user32 = ctypes.windll.user32
    user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.SendMessageW.restype = wintypes.LPARAM
    # Client coordinates are only used to construct a normal WinForms mouse
    # event; the native handler determines click-versus-drag from cursor delta.
    coordinate = (24 << 16) | 24
    user32.SendMessageW(handle, 0x0201, 0x0001, coordinate)  # WM_LBUTTONDOWN
    user32.SendMessageW(handle, 0x0202, 0x0000, coordinate)  # WM_LBUTTONUP
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        after = inspect_assistant_native_interaction(window)
        if (
            after["primary_activation_count"] == before["primary_activation_count"] + 1
            and after["interaction_animation_count"] == before["interaction_animation_count"] + 1
        ):
            return {"before": before, "after": after, "status": "PASS"}
        time.sleep(0.05)
    raise RuntimeError("ASSISTANT_NATIVE_PRIMARY_CLICK_TIMEOUT")


def invoke_assistant_physical_primary_click(window: webview.Window) -> dict[str, Any]:
    """Exercise the real pointer path; unlike SendMessage this hits Windows input routing."""
    from ctypes import wintypes

    class MouseInput(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG), ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
        ]

    class InputUnion(ctypes.Union):
        _fields_ = [("mi", MouseInput)]

    class Input(ctypes.Structure):
        _anonymous_ = ("union",)
        _fields_ = [("type", wintypes.DWORD), ("union", InputUnion)]

    class NativePoint(ctypes.Structure):
        _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

    ready_deadline = time.monotonic() + 4.0
    before = inspect_assistant_native_interaction(window)
    while before["animation_locked"] and time.monotonic() < ready_deadline:
        time.sleep(0.05)
        before = inspect_assistant_native_interaction(window)
    if before["animation_locked"]:
        raise RuntimeError("ASSISTANT_PHYSICAL_PRIMARY_CLICK_LOCKED")
    form = window.native
    target: dict[str, int] = {}

    import clr
    clr.AddReference("System.Windows.Forms")
    from System import Action
    from System.Drawing import Point

    def locate() -> None:
        overlay = _ASSISTANT_NATIVE_OVERLAYS.get(int(form.Handle.ToInt64()))
        if overlay is None:
            raise RuntimeError("ASSISTANT_NATIVE_OVERLAY_NOT_READY")
        form.TopMost = True
        form.Enabled = True
        form.Show()
        form.BringToFront()
        form.Activate()
        picture = overlay["picture"]
        picture.Visible = True
        picture.Enabled = True
        picture.BringToFront()
        picture.Refresh()
        form.Refresh()
        origin = picture.PointToScreen(Point(0, 0))
        point = picture.PointToScreen(Point(max(1, picture.Width // 2), max(1, picture.Height // 2)))
        target.update({
            "x": int(point.X),
            "y": int(point.Y),
            "picture_left": int(origin.X),
            "picture_top": int(origin.Y),
            "picture_width": int(picture.Width),
            "picture_height": int(picture.Height),
            "form_handle": int(form.Handle.ToInt64()),
            "picture_handle": int(picture.Handle.ToInt64()),
            "picture_visible": bool(picture.Visible),
            "picture_enabled": bool(picture.Enabled),
            "form_visible": bool(form.Visible),
            "form_enabled": bool(form.Enabled),
            "form_opacity": float(form.Opacity),
        })

    form.Invoke(Action(locate))
    user32 = ctypes.windll.user32
    original = wintypes.POINT()
    if not user32.GetCursorPos(ctypes.byref(original)):
        raise RuntimeError("ASSISTANT_CURSOR_READ_FAILED")
    user32.WindowFromPoint.argtypes = [NativePoint]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.SetWindowPos.argtypes = [
        wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, ctypes.c_int, wintypes.UINT,
    ]
    user32.SetWindowPos.restype = wintypes.BOOL

    def inspect_pointer_target() -> tuple[int, int]:
        hit = int(user32.WindowFromPoint(NativePoint(target["x"], target["y"])) or 0)
        root = int(user32.GetAncestor(hit, 2) or 0) if hit else 0
        return hit, root

    hit_window, hit_root = inspect_pointer_target()
    if hit_root != target["form_handle"]:
        raised = bool(user32.SetWindowPos(
            target["form_handle"], -1, 0, 0, 0, 0,
            0x0001 | 0x0002 | 0x0040,
        ))
        target["set_window_pos"] = raised
        time.sleep(0.08)
        hit_window, hit_root = inspect_pointer_target()
    if hit_root != target["form_handle"]:
        centre_x = target["picture_width"] // 2
        centre_y = target["picture_height"] // 2
        candidates = sorted(
            (
                (local_x - centre_x) ** 2 + (local_y - centre_y) ** 2,
                local_x,
                local_y,
            )
            for local_y in range(2, target["picture_height"] - 1, 3)
            for local_x in range(2, target["picture_width"] - 1, 3)
        )
        for _distance, local_x, local_y in candidates:
            candidate_x = target["picture_left"] + local_x
            candidate_y = target["picture_top"] + local_y
            candidate_hit = int(user32.WindowFromPoint(NativePoint(candidate_x, candidate_y)) or 0)
            candidate_root = int(user32.GetAncestor(candidate_hit, 2) or 0) if candidate_hit else 0
            if candidate_root == target["form_handle"]:
                target.update({
                    "x": candidate_x,
                    "y": candidate_y,
                    "local_x": local_x,
                    "local_y": local_y,
                })
                hit_window, hit_root = candidate_hit, candidate_root
                break
    target.update({"hit_window": hit_window, "hit_root": hit_root})
    if hit_root != target["form_handle"]:
        user32.SetCursorPos(original.x, original.y)
        raise RuntimeError(
            "ASSISTANT_PHYSICAL_TARGET_NOT_TOPMOST:"
            + json.dumps(target, ensure_ascii=False, sort_keys=True)
        )
    if not user32.SetCursorPos(target["x"], target["y"]):
        user32.SetCursorPos(original.x, original.y)
        raise RuntimeError("ASSISTANT_CURSOR_POSITION_FAILED")
    time.sleep(0.08)
    inputs = (Input * 2)()
    inputs[0].type = 0
    inputs[0].mi = MouseInput(0, 0, 0, 0x0002, 0, None)
    inputs[1].type = 0
    inputs[1].mi = MouseInput(0, 0, 0, 0x0004, 0, None)
    try:
        sent = int(user32.SendInput(2, ctypes.byref(inputs), ctypes.sizeof(Input)))
        if sent != 2:
            raise RuntimeError("ASSISTANT_SEND_INPUT_INCOMPLETE")
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            after = inspect_assistant_native_interaction(window)
            if (
                after["primary_activation_count"] == before["primary_activation_count"] + 1
                and after["interaction_animation_count"] == before["interaction_animation_count"] + 1
            ):
                settle_deadline = time.monotonic() + 3.0
                settled = inspect_assistant_native_interaction(window)
                while settled["animation_locked"] and time.monotonic() < settle_deadline:
                    time.sleep(0.05)
                    settled = inspect_assistant_native_interaction(window)
                if settled["animation_locked"]:
                    raise RuntimeError("ASSISTANT_PHYSICAL_INTERACTION_DID_NOT_SETTLE")
                return {
                    "before": before,
                    "after": after,
                    "settled": settled,
                    "target_screen": target,
                    "send_input_count": sent,
                    "status": "PASS",
                }
            time.sleep(0.05)
        raise RuntimeError("ASSISTANT_PHYSICAL_PRIMARY_CLICK_TIMEOUT")
    finally:
        user32.SetCursorPos(original.x, original.y)


def invoke_assistant_physical_drag(
    window: webview.Window, dx: int = -120, dy: int = -80
) -> dict[str, Any]:
    """Drag the native pet through the real Windows pointer route."""
    from ctypes import wintypes

    class MouseInput(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG), ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
        ]

    class InputUnion(ctypes.Union):
        _fields_ = [("mi", MouseInput)]

    class Input(ctypes.Structure):
        _anonymous_ = ("union",)
        _fields_ = [("type", wintypes.DWORD), ("union", InputUnion)]

    import clr
    clr.AddReference("System.Windows.Forms")
    from System import Action
    from System.Drawing import Point

    form = window.native
    target: dict[str, int] = {}

    def locate() -> None:
        overlay = _ASSISTANT_NATIVE_OVERLAYS.get(int(form.Handle.ToInt64()))
        if overlay is None:
            raise RuntimeError("ASSISTANT_NATIVE_OVERLAY_NOT_READY")
        form.TopMost = True
        form.Enabled = True
        form.Show()
        form.BringToFront()
        picture = overlay["picture"]
        picture.Visible = True
        picture.Enabled = True
        picture.BringToFront()
        picture.Refresh()
        point = picture.PointToScreen(
            Point(max(2, picture.Width // 2), max(2, picture.Height // 2))
        )
        target.update({
            "start_x": int(point.X),
            "start_y": int(point.Y),
            "form_handle": int(form.Handle.ToInt64()),
        })

    form.Invoke(Action(locate))
    before = inspect_assistant_native_interaction(window)
    user32 = ctypes.windll.user32
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    original = wintypes.POINT()
    if not user32.GetCursorPos(ctypes.byref(original)):
        raise RuntimeError("ASSISTANT_CURSOR_READ_FAILED")
    if not user32.SetCursorPos(target["start_x"], target["start_y"]):
        raise RuntimeError("ASSISTANT_CURSOR_POSITION_FAILED")
    time.sleep(0.08)

    down = Input()
    down.type = 0
    down.mi = MouseInput(0, 0, 0, 0x0002, 0, None)
    up = Input()
    up.type = 0
    up.mi = MouseInput(0, 0, 0, 0x0004, 0, None)
    released = False
    try:
        # A synthetic pointer probe must wait for the shaped top-level HWND to
        # become the real hit target. Under a presentation flood, BringToFront
        # and Windows hit-test publication can trail the UI callback briefly;
        # moving before this handshake turns the drag into an unrelated desktop
        # gesture and produces a false zero-distance result.
        hit_deadline = time.monotonic() + 2.5
        hit_window = 0
        hit_root = 0
        hit_point = wintypes.POINT(target["start_x"], target["start_y"])
        while time.monotonic() < hit_deadline:
            hit_window = int(user32.WindowFromPoint(hit_point) or 0)
            hit_root = int(user32.GetAncestor(hit_window, 2) or 0) if hit_window else 0
            if hit_root == target["form_handle"]:
                break
            time.sleep(0.025)
        if hit_root != target["form_handle"]:
            raise RuntimeError(
                f"ASSISTANT_DRAG_HIT_TARGET_NOT_READY:{hit_window},{hit_root}"
            )
        if int(user32.SendInput(1, ctypes.byref(down), ctypes.sizeof(Input))) != 1:
            raise RuntimeError("ASSISTANT_DRAG_MOUSE_DOWN_FAILED")
        # Do not race queued WinForms invokes. The movement begins only after
        # the production MouseDown handler has acquired drag ownership.
        down_deadline = time.monotonic() + 2.5
        down_state = inspect_assistant_native_interaction(window)
        while not down_state["drag_active"] and time.monotonic() < down_deadline:
            time.sleep(0.025)
            down_state = inspect_assistant_native_interaction(window)
        if not down_state["drag_active"]:
            raise RuntimeError("ASSISTANT_DRAG_MOUSE_DOWN_NOT_CAPTURED")
        steps = 12
        for step in range(1, steps + 1):
            x = target["start_x"] + int(round(dx * step / steps))
            y = target["start_y"] + int(round(dy * step / steps))
            if not user32.SetCursorPos(x, y):
                raise RuntimeError("ASSISTANT_DRAG_CURSOR_MOVE_FAILED")
            time.sleep(0.025)
        if int(user32.SendInput(1, ctypes.byref(up), ctypes.sizeof(Input))) != 1:
            raise RuntimeError("ASSISTANT_DRAG_MOUSE_UP_FAILED")
        released = True
        deadline = time.monotonic() + 5.0
        after = inspect_assistant_native_interaction(window)
        while (after["drag_active"] or after["drag_timer_enabled"]) and time.monotonic() < deadline:
            time.sleep(0.05)
            after = inspect_assistant_native_interaction(window)
        actual_dx = int(after["form_left"]) - int(before["form_left"])
        actual_dy = int(after["form_top"]) - int(before["form_top"])
        follows_pointer = abs(actual_dx - int(dx)) <= 5 and abs(actual_dy - int(dy)) <= 5
        if not follows_pointer:
            raise RuntimeError(
                f"ASSISTANT_DRAG_DID_NOT_FOLLOW_POINTER:{actual_dx},{actual_dy}"
            )
        if after["primary_activation_count"] != before["primary_activation_count"]:
            raise RuntimeError("ASSISTANT_DRAG_TRIGGERED_PRIMARY_ACTION")
        return {
            "before": before,
            "after": after,
            "requested_delta": {"x": int(dx), "y": int(dy)},
            "actual_delta": {"x": actual_dx, "y": actual_dy},
            "follows_pointer": follows_pointer,
            "status": "PASS",
        }
    finally:
        if not released:
            user32.SendInput(1, ctypes.byref(up), ctypes.sizeof(Input))
        user32.SetCursorPos(original.x, original.y)


def capture_screen_rectangle(bounds: dict[str, int], destination: Path) -> dict[str, Any]:
    import clr
    clr.AddReference("System.Drawing")
    from System.Drawing import Bitmap, CopyPixelOperation, Graphics, Point, Size
    from System.Drawing.Imaging import ImageFormat

    if destination.exists():
        raise FileExistsError(destination)
    capture_root = _windows_short_existing_path(
        Path(tempfile.gettempdir()).resolve()
    ) / "Memorive-Capture"
    capture_root.mkdir(parents=True, exist_ok=True)
    temporary = capture_root / (
        f"capture-{os.getpid()}-{threading.get_ident()}-{time.time_ns()}.png"
    )
    width = int(bounds["width"])
    height = int(bounds["height"])
    bitmap = Bitmap(width, height)
    graphics = Graphics.FromImage(bitmap)
    try:
        graphics.CopyFromScreen(
            Point(int(bounds["left"]), int(bounds["top"])),
            Point(0, 0),
            Size(width, height),
            CopyPixelOperation.SourceCopy,
        )
        bitmap.Save(str(temporary), ImageFormat.Png)
    finally:
        graphics.Dispose()
        bitmap.Dispose()
    try:
        with temporary.open("rb") as source, destination.open("xb") as target:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                target.write(chunk)
    finally:
        temporary.unlink(missing_ok=True)
    return {
        "path": str(destination),
        "bytes": destination.stat().st_size,
        "sha256": sha256_file(destination),
    }


def inspect_assistant_desktop_transparency(
    window: webview.Window, evidence_dir: Path, phase: str
) -> dict[str, Any]:
    import clr
    clr.AddReference("System.Drawing")
    clr.AddReference("System.Windows.Forms")
    from System import Action, Array, Byte
    from System.Drawing import Bitmap
    from System.IO import MemoryStream

    form = window.native
    bounds = inspect_assistant_visibility(window)

    def reveal() -> None:
        form.Show()
        form.TopMost = True
        form.BringToFront()
        form.Update()

    def conceal() -> None:
        form.Hide()

    def flush_desktop_compositor() -> None:
        try:
            ctypes.windll.dwmapi.DwmFlush()
        except Exception:
            time.sleep(0.02)

    visible_path = evidence_dir / f"pywebview_assistant_desktop_{phase}.png"
    underlay_before_path = evidence_dir / f"pywebview_assistant_underlay_before_{phase}.png"
    underlay_after_path = evidence_dir / f"pywebview_assistant_underlay_after_{phase}.png"
    try:
        form.Invoke(Action(conceal))
        flush_desktop_compositor()
        underlay_before_capture = capture_screen_rectangle(bounds, underlay_before_path)
        form.Invoke(Action(reveal))
        flush_desktop_compositor()
        visible_capture = capture_screen_rectangle(bounds, visible_path)
        form.Invoke(Action(conceal))
        flush_desktop_compositor()
        underlay_after_capture = capture_screen_rectangle(bounds, underlay_after_path)
    finally:
        form.Invoke(Action(reveal))
        flush_desktop_compositor()

    def bitmap_from_bytes(path: Path) -> tuple[Any, Any]:
        stream = MemoryStream(Array[Byte](path.read_bytes()))
        return Bitmap(stream), stream

    visible_bitmap, visible_stream = bitmap_from_bytes(visible_path)
    underlay_before_bitmap, underlay_before_stream = bitmap_from_bytes(
        underlay_before_path
    )
    underlay_after_bitmap, underlay_after_stream = bitmap_from_bytes(
        underlay_after_path
    )
    try:
        width = int(visible_bitmap.Width)
        height = int(visible_bitmap.Height)
        if any(
            width != int(bitmap.Width) or height != int(bitmap.Height)
            for bitmap in (underlay_before_bitmap, underlay_after_bitmap)
        ):
            raise RuntimeError("ASSISTANT_DESKTOP_CAPTURE_SIZE_MISMATCH")
        patch = max(6, min(12, width // 10, height // 10))
        corner_points: set[tuple[int, int]] = set()
        for start_x, start_y in (
            (0, 0), (width - patch, 0),
            (0, height - patch), (width - patch, height - patch),
        ):
            for x in range(start_x, start_x + patch):
                for y in range(start_y, start_y + patch):
                    corner_points.add((x, y))
        corner_exact_matches = 0
        corner_tolerant_matches = 0
        corner_max_rgb_delta = 0
        corner_dynamic_underlay_pixels = 0
        tolerance = 24
        for x, y in corner_points:
            visible_pixel = visible_bitmap.GetPixel(x, y)
            before_pixel = underlay_before_bitmap.GetPixel(x, y)
            after_pixel = underlay_after_bitmap.GetPixel(x, y)
            if visible_pixel.ToArgb() in {before_pixel.ToArgb(), after_pixel.ToArgb()}:
                corner_exact_matches += 1
            deltas = []
            bracket_delta = 0
            underlay_delta = 0
            for channel in ("R", "G", "B"):
                visible_value = int(getattr(visible_pixel, channel))
                before_value = int(getattr(before_pixel, channel))
                after_value = int(getattr(after_pixel, channel))
                deltas.append(min(
                    abs(visible_value - before_value),
                    abs(visible_value - after_value),
                ))
                lower, upper = sorted((before_value, after_value))
                bracket_delta += max(lower - visible_value, 0, visible_value - upper)
                underlay_delta += abs(before_value - after_value)
            rgb_delta = sum(deltas)
            corner_max_rgb_delta = max(corner_max_rgb_delta, rgb_delta)
            if underlay_delta > tolerance:
                corner_dynamic_underlay_pixels += 1
            # The visible frame is bracketed by two compositor-synchronised
            # underlay frames. A transparent pixel either matches one side or
            # falls between them while a live wallpaper advances.
            if rgb_delta <= tolerance or bracket_delta <= 12:
                corner_tolerant_matches += 1
        changed_pixels = 0
        for x in range(width):
            for y in range(height):
                visible_pixel = visible_bitmap.GetPixel(x, y)
                before_pixel = underlay_before_bitmap.GetPixel(x, y)
                after_pixel = underlay_after_bitmap.GetPixel(x, y)
                before_delta = sum(
                    abs(int(getattr(visible_pixel, channel)) - int(getattr(before_pixel, channel)))
                    for channel in ("R", "G", "B")
                )
                after_delta = sum(
                    abs(int(getattr(visible_pixel, channel)) - int(getattr(after_pixel, channel)))
                    for channel in ("R", "G", "B")
                )
                if min(before_delta, after_delta) > tolerance:
                    changed_pixels += 1
    finally:
        visible_bitmap.Dispose()
        underlay_before_bitmap.Dispose()
        underlay_after_bitmap.Dispose()
        visible_stream.Dispose()
        underlay_before_stream.Dispose()
        underlay_after_stream.Dispose()

    corner_exact_ratio = corner_exact_matches / len(corner_points)
    corner_ratio = corner_tolerant_matches / len(corner_points)
    # When the desktop below the transparent form changes between the two
    # bracket captures (live wallpaper, WebView repaint, notification fade),
    # tolerant matching is allowed a small dynamic margin. Exact corner
    # matching still has to stay high, so an opaque rectangular host cannot
    # pass by merely falling between the two underlay colours.
    minimum_corner_ratio = 0.82 if corner_dynamic_underlay_pixels else 0.90
    minimum_corner_exact_ratio = 0.75
    background_transparent = (
        corner_ratio >= minimum_corner_ratio
        and corner_exact_ratio >= minimum_corner_exact_ratio
        and changed_pixels >= 100
    )
    return {
        "schema_version": "DesktopAssistantAssistantDesktopTransparencyReceipt-v2",
        "bounds": bounds,
        "visible_capture": visible_capture,
        "underlay_before_capture": underlay_before_capture,
        "underlay_after_capture": underlay_after_capture,
        "corner_sample_count": len(corner_points),
        "corner_exact_match_count": corner_exact_matches,
        "corner_exact_match_ratio": corner_exact_ratio,
        "corner_tolerant_match_count": corner_tolerant_matches,
        "corner_rgb_delta_tolerance": tolerance,
        "corner_max_rgb_delta": corner_max_rgb_delta,
        "corner_dynamic_underlay_pixel_count": corner_dynamic_underlay_pixels,
        "dynamic_underlay_detected": corner_dynamic_underlay_pixels > 0,
        "transparent_corner_match_ratio": corner_ratio,
        "minimum_transparent_corner_match_ratio": minimum_corner_ratio,
        "minimum_corner_exact_match_ratio": minimum_corner_exact_ratio,
        "foreground_non_underlay_pixel_count": changed_pixels,
        "native_background_transparent": background_transparent,
        "status": "PASS" if background_transparent else "FAIL",
    }
