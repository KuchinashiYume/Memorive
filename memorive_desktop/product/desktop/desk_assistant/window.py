"""The desk assistant's window: a small borderless window the shape of the face, which can be clicked, dragged and
right-clicked. What it shows is player.py's business.

It lives on the main window's thread. The methods of the first part may be called from any thread, the rest is called
by the window itself.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable

import clr

clr.AddReference("System.Drawing")
clr.AddReference("System.Windows.Forms")
from System import Action  # noqa: E402
from System.Drawing import Color, Point, Rectangle, Region, Size  # noqa: E402
from System.Windows.Forms import (  # noqa: E402
    AutoScaleMode, CloseReason, Cursor, Cursors, Form, FormBorderStyle, FormStartPosition, MouseButtons, PictureBox,
    PictureBoxSizeMode, Timer,
)

from app_files import resource_root  # noqa: E402
from desk_assistant import drawing  # noqa: E402
from desk_assistant.actions import HIDE, OPEN_MAIN, Actions  # noqa: E402
from desk_assistant.faces import Faces, input_rows  # noqa: E402
from desk_assistant.menu import PetMenu  # noqa: E402
from desk_assistant.motions import TICK_MS, Pose  # noqa: E402
from desk_assistant.player import Player  # noqa: E402
from desk_assistant.presenter import Receipts  # noqa: E402
from desk_assistant.surface import LayeredPetSurface, pet_canvas_bounds  # noqa: E402
from memorive.platform.language.text import choose  # noqa: E402
from product_identity import BRAND  # noqa: E402

if TYPE_CHECKING:
    from memorive.desktop.api import ProductApi

PICTURES_KEPT = 256  # pictures of a face in a pose that are kept, so that a motion that repeats is not drawn again


@dataclass
class Drag:
    cursor_x: int
    cursor_y: int
    left: int
    top: int
    moved: bool = False


class PetWindow:
    def __init__(self, api: ProductApi, icon: Any = None) -> None:
        self.api = api
        self._leaving = False
        self.form = form = self._borderless(icon)
        self.surface = LayeredPetSurface(form)
        self.shown: tuple[Any, ...] | None = None  # the step and the pose on the screen
        self.image: Any = None  # its picture
        self.pictures: dict[tuple[Any, ...], Any] = {}
        self._region: Any = None
        self.drag: Drag | None = None
        self.drag_moves = 0
        self.drag_target: dict[str, int] | None = None

        self.ticks = self._timer(TICK_MS, self.on_tick)
        self.blink_timer = self._timer(TICK_MS, self.on_blink)
        self.look_timer = self._timer(40, self.on_look_tick)
        self.drag_timer = self._timer(16, self.on_drag_tick)
        self.receipts = Receipts(api.record_assistant_presentation_receipt)
        self.actions = Actions(api)
        self.faces = Faces(drawing, resource_root() / "assets" / "illustrations" / "memorive-symbol.png",
                           api.expression_pack_for_assistant())
        self.input_rows = self._input_rows()
        self.player = Player(self.faces, self, self.receipts.add)
        self.menu = PetMenu(api, self.actions, self.player)
        self.picture = self._hit_surface()

        form.ClientSizeChanged += lambda _sender, _event: self.place()
        form.VisibleChanged += self._on_visible_changed
        form.FormClosing += self._on_closing
        form.Disposed += self._on_disposed
        form.Controls.Add(self.picture)
        self.place()
        self.player.show("idle")
        self._sync_look_timer()
        api.attach_expression_pack_listener(lambda: form.BeginInvoke(Action(self.reload_faces)))

    # --- from any thread

    def on_ui(self, work: Callable[[], Any]) -> Any:
        """Run work on the window's thread and return what it returned."""
        answer: list[Any] = []
        self.form.Invoke(Action(lambda: answer.append(work())))
        return answer[0]

    def is_visible(self) -> bool:
        return self.on_ui(lambda: self.visible)

    def set_visible(self, visible: bool) -> bool:
        """Returns whether it is visible now."""
        def apply() -> bool:
            if visible:
                self.form.Show()
                self.form.TopMost = True
                self.form.BringToFront()
            else:
                self.form.Hide()
            return self.visible
        return self.on_ui(apply)

    def move(self, x: int, y: int, width: int, height: int) -> tuple[int, int, int, int]:
        """Returns where it is now; in pixels of the desktop."""
        def apply() -> tuple[int, int, int, int]:
            self.form.SetBounds(x, y, width, height)
            self.form.TopMost = True
            self.form.BringToFront()
            return int(self.form.Left), int(self.form.Top), int(self.form.Width), int(self.form.Height)
        return self.on_ui(apply)

    def destroy(self) -> None:
        """The program ends."""
        self._leaving = True
        self.form.Invoke(Action(self.form.Close))

    # --- what it is made of

    def _borderless(self, icon: Any) -> Any:
        form = Form()
        form.Text = BRAND + choose(self.api._current_preferences()["language"],
                                   " 桌面助手", " Desktop Assistant", " デスクトップアシスタント")
        if icon is not None:
            form.Icon = icon
        form.FormBorderStyle = getattr(FormBorderStyle, "None")
        form.AutoScaleMode = getattr(AutoScaleMode, "None")  # its size follows the monitor it is placed on (move)
        form.StartPosition = FormStartPosition.Manual
        form.Size = Size(90, 90)
        form.ShowInTaskbar = False
        form.TopMost = True
        # Keep antialiased edge coverage through desktop composition. A colour
        # key flattens partial alpha against its matte and creates light fringes.
        form.AllowTransparency = True
        form.BackColor = Color.FromArgb(240, 240, 240)
        form.TransparencyKey = Color.Empty
        form.Opacity = 1.0
        form.Handle.ToInt64()  # create it now: calls from other threads need it
        return form

    def _timer(self, interval: int, on_tick: Callable[[Any, Any], None]) -> Any:
        timer = Timer()
        timer.Interval = interval
        timer.Tick += on_tick
        return timer

    def _hit_surface(self) -> Any:
        """What the mouse meets; the face itself is drawn by the surface."""
        picture = PictureBox()
        picture.Name = "DesktopNativePetHitSurface"
        picture.BackColor = Color.Transparent
        # Startup and monitor-DPI transitions can temporarily give the
        # host unequal dimensions. Never distort the square sprite canvas.
        picture.SizeMode = PictureBoxSizeMode.Zoom
        picture.Cursor = Cursors.Hand
        picture.TabStop = False
        picture.MouseDown += self.on_mouse_down
        picture.MouseMove += lambda _sender, _event: self._follow_pointer()
        picture.MouseUp += self.on_mouse_up
        picture.MouseCaptureChanged += self._on_capture_changed
        picture.ContextMenuStrip = self.menu.strip
        return picture

    # --- the player's screen

    @property
    def visible(self) -> bool:
        return bool(self.form.Visible)

    @property
    def menu_open(self) -> bool:
        return self.menu.open

    def show(self, key: str, pose: Pose) -> None:
        wanted = (key, round(pose.offset_x, 2), round(pose.offset_y, 2), round(pose.rotation_degrees, 2),
                  round(pose.scale, 3), round(pose.opacity, 2))
        if wanted == self.shown:
            return
        picture = self.pictures.get(wanted)
        if picture is None:
            picture = drawing.posed(self.faces.bitmap(key), pose, self.faces.softened(key))
            if len(self.pictures) >= PICTURES_KEPT:
                oldest = next(kept for kept in self.pictures if kept != self.shown)
                self.pictures.pop(oldest).Dispose()
            self.pictures[wanted] = picture
        self.picture.Image = self.image = picture
        self.shown = wanted
        self.surface.present(picture)

    def start_ticks(self) -> None:
        self.ticks.Start()

    def stop_ticks(self) -> None:
        self.ticks.Stop()

    def blink_in(self, milliseconds: int) -> None:
        self.blink_timer.Interval = milliseconds
        self.blink_timer.Start()

    def cancel_blink(self) -> None:
        self.blink_timer.Stop()

    # --- timers

    def on_tick(self, _sender: Any, _event: Any) -> None:
        self.player.tick()

    def on_blink(self, _sender: Any, _event: Any) -> None:
        self.player.blink()

    def on_look_tick(self, _sender: Any, _event: Any) -> None:
        self.player.look_tick()

    def on_drag_tick(self, _sender: Any, _event: Any) -> None:
        self._follow_pointer()

    def _sync_look_timer(self) -> None:
        self.look_timer.Enabled = self.faces.pictured and self.visible

    # --- another pack (Settings › 表情包)

    def reload_faces(self) -> None:
        before = self.faces.change(self.api.expression_pack_for_assistant()) + list(self.pictures.values())
        self.pictures = {}
        self.shown = None
        self.input_rows = self._input_rows()
        self._shape()
        self.player.faces_changed()
        for picture in before:
            picture.Dispose()
        self._sync_look_timer()

    # --- place and shape

    def _input_rows(self) -> tuple[tuple[int, int, int], ...]:
        return input_rows(self.faces.pictured, () if self.faces.pictured else drawing.alpha_rows(self.faces.bitmap("idle")))

    def place(self) -> None:
        left, top, side = pet_canvas_bounds(self.form.ClientSize.Width, self.form.ClientSize.Height)
        self.picture.Location = Point(left, top)
        self.picture.Size = Size(side, side)
        self._shape()
        self.picture.BringToFront()
        if self.image is not None:
            self.surface.present(self.image)

    def _shape(self) -> None:
        """The window ends where the face ends: its transparent corners take no click and are not a box in the way."""
        left, top, side = pet_canvas_bounds(self.form.ClientSize.Width, self.form.ClientSize.Height)
        region = Region()
        region.MakeEmpty()
        for row, row_left, row_right in self.input_rows:
            x, right = left + row_left * side // 224, left + (row_right * side + 223) // 224
            y, bottom = top + row * side // 224, top + ((row + 1) * side + 223) // 224
            if right > x and bottom > y:
                region.Union(Rectangle(x, y, right - x, bottom - y))
        if not self.input_rows:
            region.Union(Rectangle(left, top, side, side))
        before, self._region = self._region, region
        self.form.Region = region
        if before is not None:
            before.Dispose()

    # --- the mouse

    def on_mouse_down(self, _sender: Any, event: Any) -> None:
        if event.Button != MouseButtons.Left:
            return
        if not self.player.garbled:
            self.player.interrupt()
        pointer = Cursor.Position
        self.drag = Drag(int(pointer.X), int(pointer.Y), int(self.form.Left), int(self.form.Top))
        self.picture.Cursor = Cursors.SizeAll
        self.picture.Capture = True
        self.drag_timer.Start()

    def on_mouse_up(self, _sender: Any, event: Any) -> None:
        if event.Button == MouseButtons.Left:
            self._end_drag(clicked=True)

    def _on_capture_changed(self, _sender: Any, _event: Any) -> None:
        if self.drag is not None and not bool(self.picture.Capture):
            self._end_drag(clicked=False)

    def _follow_pointer(self) -> None:
        drag = self.drag
        if drag is None:
            return
        pointer = Cursor.Position
        dx, dy = int(pointer.X) - drag.cursor_x, int(pointer.Y) - drag.cursor_y
        if dx * dx + dy * dy >= 36:
            drag.moved = True
        if not drag.moved:
            return
        if self.player.garbled:
            self.player.interrupt()
        self.player.dragged()
        self.form.Left = drag.left + dx
        self.form.Top = drag.top + dy
        self.drag_moves += 1
        self.drag_target = {"x": drag.left + dx, "y": drag.top + dy}

    def _end_drag(self, *, clicked: bool) -> None:
        drag = self.drag
        if drag is None:
            return
        self.drag_timer.Stop()
        self._follow_pointer()
        self.drag = None
        self.picture.Capture = False
        self.picture.Cursor = Cursors.Hand
        if clicked and not drag.moved:
            self.player.click()
            self.actions.run(OPEN_MAIN)
            return
        if not drag.moved and self.player.garbled:
            return
        self.player.let_go()
        self.actions.keep_place(int(self.form.Left), int(self.form.Top))

    # --- showing, hiding, closing

    def _on_visible_changed(self, _sender: Any, _event: Any) -> None:
        if self.visible:
            self.picture.Visible = True
            self.picture.Enabled = True
            self.picture.BringToFront()
            if self.image is not None:
                self.surface.present(self.image)
            self.player.schedule_blink()
            self._sync_look_timer()
        else:
            self.look_timer.Stop()
            self.drag_timer.Stop()
            self.drag = None
            self.picture.Capture = False
            self.player.stop()

    def _on_closing(self, _sender: Any, event: Any) -> None:
        """Alt+F4 hides it, as its menu does; only the end of the program closes it."""
        if event.CloseReason == CloseReason.UserClosing and not self._leaving:
            event.Cancel = True
            self.actions.run(HIDE)

    def _on_disposed(self, _sender: Any, _event: Any) -> None:
        for timer in (self.ticks, self.blink_timer, self.look_timer, self.drag_timer):
            timer.Stop()
            timer.Dispose()
        self.receipts.close()
        self.surface.dispose()
        for picture in (*self.pictures.values(), *self.faces.bitmaps()):
            picture.Dispose()
        self.pictures = {}
        self.image = None
        if self._region is not None:
            self._region.Dispose()
