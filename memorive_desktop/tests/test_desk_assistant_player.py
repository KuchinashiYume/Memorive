"""What the desk assistant shows and when (product/desktop/desk_assistant/player.py), without a window: the faces and
the screen are stand-ins, the clock is the test's."""
from __future__ import annotations

from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "product" / "desktop"))

from desk_assistant import player as player_module  # noqa: E402
from desk_assistant.face_texts import garbled  # noqa: E402
from desk_assistant.motions import STILL, TICK_MS  # noqa: E402
from desk_assistant.player import Player, Presentation  # noqa: E402


class Faces:
    """Every face is a text of its own."""

    def pick(self, face: str) -> None:
        pass

    def text(self, face: str) -> str:
        return face.removeprefix("text:")

    def text_face(self, text: str) -> str:
        return "text:" + text

    def key(self, face: str, elapsed_ms: float, *, first_step: bool) -> str:
        return face


class Screen:
    visible = True
    menu_open = False

    def __init__(self) -> None:
        self.ticking = False
        self.blink_due: int | None = None
        self.poses: list[tuple[str, object]] = []

    def show(self, key, pose) -> None:
        self.poses.append((key, pose))

    def start_ticks(self) -> None:
        self.ticking = True

    def stop_ticks(self) -> None:
        self.ticking = False

    def blink_in(self, milliseconds: int) -> None:
        self.blink_due = milliseconds

    def cancel_blink(self) -> None:
        self.blink_due = None


class Clock:
    now = 100.0

    def perf_counter(self) -> float:
        return self.now


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    clock = Clock()
    monkeypatch.setattr(player_module, "time", clock)
    return clock


@pytest.fixture
def pet(clock: Clock) -> Player:
    receipts: list[dict] = []
    pet = Player(Faces(), Screen(), receipts.append)
    pet.receipts = receipts
    pet.show("idle")
    return pet


def present(pet: Player, animation: str, reason: str = "R", *, delivery: str | None = None, dragging: bool = False,
            already_shown: bool = False, reduced: bool = False) -> str:
    return pet.present(Presentation(animation, reason, "memorive://job/1", delivery, reduced),
                       already_shown=already_shown, dragging=dragging)


def play_out(pet: Player, clock: Clock) -> int:
    """Let the motions run until nothing plays; returns the number of ticks."""
    ticks = 0
    while pet.screen.ticking:
        clock.now += TICK_MS / 1000
        pet.tick()
        ticks += 1
        assert ticks < 200
    return ticks


def events(pet: Player) -> list[tuple[str, str]]:
    return [(receipt["reason_code"], receipt["event"]) for receipt in pet.receipts]


def test_a_motion_plays_once_and_ends_on_the_resting_face(pet: Player, clock: Clock) -> None:
    assert present(pet, "SUCCESS", "JOB_TERMINAL_SUCCESS") == "STARTED"
    assert pet.playing and pet.frame.startswith("text:")  # the new face decodes in
    assert play_out(pet, clock) == 14  # 1400 ms
    assert not pet.playing and pet.frame == "idle"
    assert events(pet) == [("JOB_TERMINAL_SUCCESS", "COMPLETED")]
    assert pet.screen.blink_due is not None


@pytest.mark.parametrize("animation, reason, face", [
    ("SUCCESS", "JOB_TERMINAL_SUCCESS", "success"), ("SUCCESS", "LOCAL_UI_SAVE_SUCCESS", "save-success"),
    ("ERROR", "LOCAL_UI_ERROR_MESSAGE", "error"), ("MESSAGE", "MESSAGE_UPDATE", "message"),
    ("ATTENTION", "HUMAN_REVIEW", "interaction"), ("WORKING", "JOB_RUNNING", "working"),
])
def test_each_presentation_shows_its_own_face(pet: Player, clock: Clock, animation: str, reason: str, face: str) -> None:
    present(pet, animation, reason)
    for _ in range(4):  # the texts of the face change come first
        clock.now += TICK_MS / 1000
        pet.tick()
    assert pet.frame == face


def test_what_comes_while_a_motion_plays_waits_and_comes_after_it(pet: Player, clock: Clock) -> None:
    present(pet, "ERROR", "FIRST")
    assert present(pet, "MESSAGE", "SECOND", delivery="message:1") == "QUEUED"
    assert present(pet, "STATIC", "THIRD") == "QUEUED"
    play_out(pet, clock)
    assert events(pet) == [("FIRST", "COMPLETED"), ("SECOND", "STARTED"), ("SECOND", "COMPLETED"), ("THIRD", "STATIC")]


def test_the_same_presentation_is_shown_once(pet: Player, clock: Clock) -> None:
    present(pet, "ERROR", "A", delivery="d1")
    assert present(pet, "ERROR", "A", delivery="d1") == "DEDUPLICATED"  # it plays
    present(pet, "ATTENTION", "B", delivery="d2")
    assert present(pet, "ATTENTION", "B", delivery="d2") == "DEDUPLICATED"  # it waits
    play_out(pet, clock)
    assert present(pet, "ATTENTION", "B", delivery="d2") == "DEDUPLICATED"  # it was the last one
    assert present(pet, "ERROR", "C", delivery="d3", already_shown=True) == "DEDUPLICATED"  # an earlier run showed it
    assert not pet.playing


def test_a_second_success_within_four_seconds_does_not_play_again(pet: Player, clock: Clock) -> None:
    present(pet, "SUCCESS", "ONE")
    assert present(pet, "SUCCESS", "TWO") == "COALESCED"
    play_out(pet, clock)
    clock.now += 2.0
    assert present(pet, "SUCCESS", "THREE") == "COALESCED"
    clock.now += 4.0
    assert present(pet, "SUCCESS", "FOUR") == "STARTED"


def test_a_repeated_presentation_leaves_the_blink_where_it_was_due(pet: Player) -> None:
    present(pet, "STATIC", "NO_ACTIVE_REAL_JOB")
    due = pet.screen.blink_due
    assert due is not None and 8000 <= due <= 18000
    for _ in range(5):  # the program repeats it every few seconds
        assert present(pet, "STATIC", "NO_ACTIVE_REAL_JOB") == "DEDUPLICATED"
        assert pet.screen.blink_due == due


def test_what_comes_during_a_blink_is_not_shown_after_it_unless_it_is_a_message(pet: Player, clock: Clock) -> None:
    pet.schedule_blink()
    pet.blink()
    assert pet.motion == "BLINK"
    assert present(pet, "WORKING", "JOB_RUNNING") == "BLINK_QUEUE_SUPPRESSED"
    assert present(pet, "MESSAGE", "M", delivery="message:7") == "QUEUED"
    assert present(pet, "ERROR", "E") == "QUEUED"
    play_out(pet, clock)
    assert events(pet) == [("M", "STARTED"), ("M", "COMPLETED"), ("E", "STARTED"), ("E", "COMPLETED")]
    assert pet.frame == "idle"


@pytest.mark.parametrize("visible, menu_open", [(False, False), (True, True)])
def test_no_blink_while_hidden_or_while_the_menu_is_open(pet: Player, visible: bool, menu_open: bool) -> None:
    pet.screen.visible, pet.screen.menu_open = visible, menu_open
    pet.schedule_blink()
    assert pet.screen.blink_due is None


def test_a_press_ends_everything_at_once(pet: Player, clock: Clock) -> None:
    present(pet, "SUCCESS", "PLAYS")
    present(pet, "ATTENTION", "WAITS")
    pet.interrupt()
    assert not pet.playing and not pet.screen.ticking and pet.frame == "idle"
    assert events(pet) == [("PLAYS", "INTERRUPTED"), ("WAITS", "INTERRUPTED")]


def test_while_it_is_dragged_only_a_message_waits(pet: Player, clock: Clock) -> None:
    pet.interrupt()
    pet.dragged()
    assert pet.frame == "drag"
    assert present(pet, "ERROR", "E", dragging=True) == "INTERRUPTED"
    assert present(pet, "MESSAGE", "M", delivery="message:1", dragging=True) == "QUEUED"
    assert pet.frame == "drag"
    pet.let_go()
    assert pet.frame == "idle"


def test_a_click_is_acknowledged_but_does_not_interrupt_a_motion_by_itself(pet: Player, clock: Clock) -> None:
    pet.click()
    assert pet.motion == "INTERACTION"
    present(pet, "ERROR", "E")
    pet.click()
    assert pet.motion == "INTERACTION"  # still the first one
    play_out(pet, clock)
    assert pet.motion == "ERROR"


def test_five_quick_clicks_show_the_face_garbled(pet: Player, clock: Clock) -> None:
    # EASTER EGG (彩蛋), intentional: not an encoding bug.
    for _ in range(5):
        pet.interrupt()
        pet.click()
        clock.now += 0.3
    assert pet.garbled and pet.frame == "text:" + garbled("interaction")
    pet.click()  # a click leaves it playing
    assert pet.garbled
    pet.interrupt()  # a drag does not
    assert not pet.garbled


def test_five_slow_clicks_do_not(pet: Player, clock: Clock) -> None:
    for _ in range(8):
        pet.interrupt()
        pet.click()
        clock.now += 1.0
    assert not pet.garbled


def test_with_reduced_motion_a_saved_or_failed_face_shows_for_its_time_without_moving(pet: Player, clock: Clock) -> None:
    assert present(pet, "SUCCESS", "LOCAL_UI_SAVE_SUCCESS", reduced=True) == "STARTED"
    assert pet.frame == "save-success"
    play_out(pet, clock)
    assert pet.frame == "idle"
    assert all(pose == STILL for _face, pose in pet.screen.poses)
    assert present(pet, "WORKING", "JOB_RUNNING", reduced=True) == "STATIC"
    assert pet.frame == "working" and not pet.screen.ticking


def test_hiding_stops_what_plays(pet: Player, clock: Clock) -> None:
    present(pet, "WORKING", "JOB_RUNNING")
    pet.stop()
    assert not pet.playing and not pet.screen.ticking and pet.screen.blink_due is None
