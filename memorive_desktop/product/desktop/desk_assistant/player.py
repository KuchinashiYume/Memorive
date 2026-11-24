"""What the desk assistant shows: one motion at a time, presentations waiting behind it, and a blink now and then while
nothing else happens.

A presentation (something the program wants shown: a job, a message, a saved setting) plays a motion over a resting
face (base_frame). A person's press ends everything at once. No window is needed here: `screen` shows a face and has
the timers (window.py; a stand-in in the tests), `record` is told what became of each presentation.
"""
from __future__ import annotations

import random
import time
from collections import Counter
from dataclasses import dataclass
from typing import Any, Callable, Protocol

from desk_assistant.face_texts import face_change_texts
from desk_assistant.faces import Faces
from desk_assistant.motions import (
    AUTO_BLINK_MAX_MS,
    AUTO_BLINK_MIN_MS,
    MOTION_DURATIONS_MS,
    STILL,
    SUCCESS_APART_MS,
    TICK_MS,
    Pose,
    base_frame_for_presentation,
    sample_motion,
)

# What comes during a blink and is listed here is stale by the time the blink ends, and is not shown after it.
STALE_AFTER_A_BLINK = {"STATIC", "BLINK", "MESSAGE", "WORKING"}


@dataclass(frozen=True)
class Presentation:
    animation: str
    reason_code: str
    locator: str | None = None
    delivery_id: str | None = None  # what must be shown exactly once has one
    reduced_motion: bool = False

    @classmethod
    def of(cls, request: dict[str, Any]) -> Presentation:
        if not isinstance(request, dict):
            raise ValueError("ASSISTANT_NATIVE_PRESENTATION_INVALID")
        return cls(
            str(request.get("animation_state", "STATIC")),
            str(request.get("reason_code", "")),
            str(request.get("locator") or "") or None,
            str(request.get("delivery_id") or "") or None,
            bool(request.get("reduced_motion")),
        )

    @property
    def motion(self) -> str:
        return self.animation.upper()

    @property
    def base_frame(self) -> str:
        return base_frame_for_presentation(self.animation, self.reason_code)

    @property
    def is_message(self) -> bool:
        return bool(self.delivery_id and self.delivery_id.startswith("message:"))

    @property
    def signature(self) -> tuple[Any, ...]:
        return (self.delivery_id, self.locator, self.animation, self.reason_code, self.reduced_motion, self.base_frame)

    def receipt(self, event: str, *, started: bool, repeated: bool = False) -> dict[str, Any]:
        return {
            "event": event,
            "locator": self.locator,
            "reason_code": self.reason_code,
            "animation_state": self.motion,
            "delivery_id": self.delivery_id,
            "reduced_motion": self.reduced_motion,
            "deduplicated": repeated,
            "single_shot_started": started,
        }


class Screen(Protocol):
    visible: bool
    menu_open: bool

    def show(self, key: str, pose: Pose) -> None: ...
    def start_ticks(self) -> None: ...
    def stop_ticks(self) -> None: ...
    def blink_in(self, milliseconds: int) -> None: ...
    def cancel_blink(self) -> None: ...


class Player:
    def __init__(self, faces: Faces, screen: Screen, record: Callable[[dict[str, Any]], None]) -> None:
        self.faces = faces
        self.screen = screen
        self.record = record
        self.counts: Counter[str] = Counter()
        # what shows
        self.frame: str | None = None
        self.key: str | None = None  # the drawn step of it
        self.pose = STILL
        self._came_on = 0.0
        self._picked: str | None = None  # the face a variant is already picked for
        # the motion
        self.base_frame = "idle"
        self.motion = "STATIC"
        self.source: str | None = None  # who started the motion that plays; None: none plays
        self.texts: list[str] = []  # the text faces a face change still has to show
        self._tick = 0
        self._face_changes = 0
        self._clicks: list[float] = []
        # the presentations
        self.reason_code = "NO_ACTIVE_REAL_JOB"
        self.reduced_motion = False
        self.active: Presentation | None = None  # the one whose motion plays
        self.queue: list[Presentation] = []
        self.last_signature: tuple[Any, ...] | None = None
        self._last_success: float | None = None
        # the blink
        self.blink_due: int | None = None
        self._face_before_blink = "idle"

    # --- showing a face

    def show(self, face: str, pose: Pose = STILL) -> None:
        if face != self.frame:
            # A face coming on shows one of its variants, from its first step.
            if self._picked != face:
                self.faces.pick(face)
            self._picked = None
            self.frame = face
            self._came_on = time.perf_counter()
        self.pose = pose
        self.key = self._key_now()
        self.screen.show(self.key, pose)

    def _key_now(self) -> str:
        elapsed_ms = (time.perf_counter() - self._came_on) * 1000.0
        return self.faces.key(self.frame, elapsed_ms, first_step=self.reduced_motion)

    def look_tick(self) -> None:
        """A face with several steps goes through them on its own clock, also between motions."""
        if self._key_now() != self.key:
            self.show(self.frame, self.pose)

    def faces_changed(self) -> None:
        """Another pack is in use: the resting face, drawn anew."""
        self.frame = self._picked = None
        self.texts = []
        self.show(self.base_frame, self.pose)

    # --- motions

    @property
    def playing(self) -> bool:
        return self.source is not None

    @property
    def garbled(self) -> bool:
        # EASTER EGG (彩蛋): clicks leave the garbled face playing; a drag still interrupts it.
        return self.playing and self.motion == "GARBLED"

    def _face_of(self, motion: str, sampled: str) -> str:
        if motion == "ERROR":
            return "error"
        if motion == "SUCCESS" and self.reason_code == "LOCAL_UI_SAVE_SUCCESS":
            return "save-success"
        if motion == "MESSAGE" and sampled == "interaction":
            return "message"
        return sampled

    def play(self, motion: str, source: str, *, base_frame: str | None = None) -> bool:
        """Whether a motion plays now; STATIC, SLEEP, DRAG and, with reduced motion, most others only show a face."""
        motion = motion.upper()
        if source == "user" and self.playing:
            return False
        self.screen.stop_ticks()
        self.cancel_blink()
        if base_frame is not None:
            self.base_frame = base_frame
        self.motion = motion
        resting = self._face_of(motion, self.base_frame)
        # With reduced motion a saved or failed face still shows for its time, without moving.
        shown_still = self.reduced_motion and resting in {"save-success", "error"}
        if motion not in MOTION_DURATIONS_MS or (self.reduced_motion and not shown_still):
            self.source = None
            self.show({"DRAG": "drag", "SLEEP": "sleep"}.get(motion, resting))
            self.schedule_blink()
            return False
        self.source = source
        self._tick = 1
        if motion == "INTERACTION":
            self.counts["interactions"] += 1
        if motion == "BLINK" and source == "auto":
            self._face_before_blink = self.base_frame
            self.counts["blinks"] += 1
        first = sample_motion(motion, 0.0, base_frame=self.base_frame)
        target = self._face_of(motion, first.frame)
        if target != self.frame:
            self.faces.pick(target)
            self._picked = target
        # A new text face decodes in, one text per tick; a picture just shows.
        text = self.faces.text(target)
        texts = () if shown_still or text is None else face_change_texts(
            self.faces.text(self.frame) or "", text, motion, self._face_changes)
        if texts and motion != "GARBLED":
            self._face_changes += 1
        self.texts = [self.faces.text_face(one) for one in texts]
        self.show(self.texts.pop(0) if self.texts else target, STILL if shown_still else first.pose)
        self.screen.start_ticks()
        if motion == "SUCCESS" and source == "presentation":
            self._last_success = time.perf_counter()
            self.counts["successes"] += 1
        return True

    def tick(self) -> None:
        sample = sample_motion(self.motion, self._tick * TICK_MS, base_frame=self.base_frame)
        self._tick += 1
        if sample.done:
            face = sample.frame
        elif self.texts:
            face = self.texts.pop(0)
        else:
            face = self._face_of(self.motion, sample.frame)
        self.show(face, STILL if self.reduced_motion else sample.pose)
        if sample.done:
            self._finish()

    def _finish(self) -> None:
        self.screen.stop_ticks()
        self.texts = []
        source, self.source = self.source, None
        self.counts["completed"] += 1
        if self.active is not None:
            self.record(self.active.receipt("COMPLETED", started=True))
            self.active = None
        if source == "auto":
            self.queue = [p for p in self.queue if p.motion not in STALE_AFTER_A_BLINK or p.is_message]
            self.base_frame = self._face_before_blink
        while self.queue:
            # One that only shows a face has no end to wait for: the next one starts at once.
            waiting = self.queue.pop(0)
            started = self._start(waiting)
            self.record(waiting.receipt("STARTED" if started else "STATIC", started=True))
            if started:
                return
        self.show(self._face_before_blink if source == "auto" else self.base_frame)
        self.schedule_blink()

    # --- presentations

    def present(self, p: Presentation, *, already_shown: bool, dragging: bool) -> str:
        """Show a presentation now or later, or not at all; returns what happened, the event of its receipt."""
        self.counts["presented"] += 1
        if already_shown or self._is_known(p):
            if not self.playing:
                self.base_frame = p.base_frame
                self.show(p.base_frame)
                # The program repeats what it wants shown every few seconds; a blink is due after 8 to 18.
                self.schedule_blink(keep=True)
            return "DEDUPLICATED"
        if dragging and not p.is_message:
            self.counts["interrupted"] += 1
            self._note(p)
            return "INTERRUPTED"
        if p.motion == "SUCCESS" and self._success_shows_or_just_did():
            self.counts["coalesced"] += 1
            self._note(p)
            return "COALESCED"
        if self.source == "auto" and p.motion in STALE_AFTER_A_BLINK and not p.is_message:
            self._note(p)
            return "BLINK_QUEUE_SUPPRESSED"
        if self.playing or dragging:
            self.queue.append(p)
            return "QUEUED"
        return "STARTED" if self._start(p) else "STATIC"

    def _is_known(self, p: Presentation) -> bool:
        return (p.signature == self.last_signature
                or self.active is not None and p.signature == self.active.signature
                or any(p.signature == waiting.signature for waiting in self.queue))

    def _note(self, p: Presentation) -> None:
        self.reason_code = p.reason_code
        self.last_signature = p.signature

    def _success_shows_or_just_did(self) -> bool:
        return (self.playing and self.motion == "SUCCESS"
                or any(waiting.motion == "SUCCESS" for waiting in self.queue)
                or self._last_success is not None
                and (time.perf_counter() - self._last_success) * 1000.0 <= SUCCESS_APART_MS)

    def _start(self, p: Presentation) -> bool:
        self._note(p)
        self.reduced_motion = p.reduced_motion
        started = self.play(p.animation, "presentation", base_frame=p.base_frame)
        if started:
            self.active = p
        return started

    # --- blinking

    def schedule_blink(self, *, keep: bool = False) -> None:
        """A blink is due in a while, if the resting face may blink; keep leaves one that is already due."""
        if keep and self.blink_due is not None:
            self.counts["blinks kept"] += 1
            return
        self.cancel_blink()
        if (not self.screen.visible or self.base_frame != "idle" or self.playing or self.reduced_motion
                or self.screen.menu_open):
            return
        self.blink_due = random.randint(AUTO_BLINK_MIN_MS, AUTO_BLINK_MAX_MS)
        self.screen.blink_in(self.blink_due)

    def cancel_blink(self) -> None:
        self.screen.cancel_blink()
        self.blink_due = None

    def blink(self) -> None:
        self.cancel_blink()
        self.play("BLINK", "auto")

    # --- the person

    def interrupt(self) -> None:
        """A press: what plays and what waits is over at once, and nothing of it comes back."""
        self.screen.stop_ticks()
        self.cancel_blink()
        over = [p for p in (self.active, *self.queue) if p is not None]
        self.active = None
        self.queue = []
        self.source = None
        self.counts["interrupted"] += len(over)
        for p in over:
            self.record(p.receipt("INTERRUPTED", started=True))
        self.show(self.base_frame)

    def click(self) -> None:
        # EASTER EGG (彩蛋), intentional: five clicks within three seconds show the face garbled
        # (GARBLED in motions.py). The garbled text is not an encoding bug.
        now = time.perf_counter()
        clicks = [moment for moment in self._clicks if now - moment < 3.0] + [now]
        self._clicks = [] if len(clicks) >= 5 else clicks
        if len(clicks) >= 5:
            self.play("GARBLED", "easter-egg")
        elif not self.garbled:
            self.play("INTERACTION", "user")

    def dragged(self) -> None:
        self.cancel_blink()
        self.motion = "DRAG"
        self.show("drag")

    def let_go(self) -> None:
        self.motion = "STATIC"
        self.show(self.base_frame)
        self.schedule_blink()

    def stop(self) -> None:
        """Nothing plays any more: the window was hidden, or a preview of the test console ends."""
        self.screen.stop_ticks()
        self.cancel_blink()
        self.source = None
