"""The desk assistant's motions: which face a motion shows at which moment, and how far it is moved, turned, scaled
and faded then. player.py plays them, one step every TICK_MS.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Final, NamedTuple

TICK_MS: Final[int] = 100
AUTO_BLINK_MIN_MS: Final[int] = 8000
AUTO_BLINK_MAX_MS: Final[int] = 18000
SUCCESS_APART_MS: Final[int] = 4000  # a second success within this time does not play again


class Pose(NamedTuple):
    offset_x: float = 0.0
    offset_y: float = 0.0
    rotation_degrees: float = 0.0
    scale: float = 1.0
    opacity: float = 1.0


STILL: Final[Pose] = Pose()


@dataclass(frozen=True, slots=True)
class MotionSample:
    frame: str
    pose: Pose = STILL
    done: bool = False


MOTION_DURATIONS_MS: Final[dict[str, int]] = {
    "INTERACTION": 1100,
    "BLINK": 3000,
    "WAKE": 900,
    "MESSAGE": 700,
    "WORKING": 900,
    "ATTENTION": 1100,
    "SUCCESS": 1400,
    "ERROR": 900,
    "GARBLED": 2000,  # EASTER EGG (彩蛋), intentional: five quick clicks show the face garbled (face_texts.py)
}


_TRANSFORM_KEYFRAMES: Final[dict[str, tuple[tuple[float, float, float, float, float, float], ...]]] = {
    # progress, x, y, rotation, scale, opacity
    "INTERACTION": (  # a small nod, no tilt
        (0.00, 0.0, 0.0, 0.0, 1.00, 1.00),
        (0.24, 0.0, 1.0, 0.0, 1.00, 1.00),
        (0.62, 0.0, 1.0, 0.0, 1.00, 1.00),
        (1.00, 0.0, 0.0, 0.0, 1.00, 1.00),
    ),
    "WAKE": (
        (0.00, 0.0, 8.0, 0.0, 0.90, 0.35),
        (0.42, 0.0, -4.0, 0.0, 1.04, 1.00),
        (0.70, 0.0, 1.0, 0.0, 0.99, 1.00),
        (1.00, 0.0, 0.0, 0.0, 1.00, 1.00),
    ),
    "MESSAGE": (
        (0.00, 0.0, 0.0, 0.0, 1.00, 1.00),
        (0.35, 0.0, -2.0, -2.0, 1.01, 1.00),
        (0.70, 0.0, 1.0, 1.0, 1.00, 1.00),
        (1.00, 0.0, 0.0, 0.0, 1.00, 1.00),
    ),
    "WORKING": (
        (0.00, 0.0, 0.0, 0.0, 1.00, 1.00),
        (0.12, -4.0, 0.0, -2.0, 1.00, 1.00),
        (0.24, 4.0, 0.0, 2.0, 1.00, 1.00),
        (0.36, -4.0, 0.0, -1.5, 1.00, 1.00),
        (0.48, 4.0, 0.0, 1.5, 1.00, 1.00),
        (0.62, -3.0, 0.0, -1.0, 1.00, 1.00),
        (0.76, 3.0, 0.0, 1.0, 1.00, 1.00),
        (0.90, -1.0, 0.0, 0.0, 1.00, 1.00),
        (1.00, 0.0, 0.0, 0.0, 1.00, 1.00),
    ),
    "SUCCESS": (
        (0.00, 0.0, 0.0, 0.0, 1.00, 1.00),
        (0.10, -5.0, 0.0, -3.0, 1.02, 1.00),
        (0.22, 5.0, 0.0, 3.0, 1.02, 1.00),
        (0.34, -4.0, 0.0, -2.0, 1.03, 1.00),
        (0.46, 4.0, 0.0, 2.0, 1.03, 1.00),
        (0.60, -3.0, 0.0, -1.0, 1.02, 1.00),
        (0.74, 3.0, 0.0, 1.0, 1.02, 1.00),
        (0.88, -1.0, 0.0, 0.0, 1.01, 1.00),
        (1.00, 0.0, 0.0, 0.0, 1.00, 1.00),
    ),
    "ERROR": (
        (0.00, 0.0, 0.0, 0.0, 1.00, 1.00),
        (0.16, -4.0, 0.0, 0.0, 1.00, 1.00),
        (0.32, 4.0, 0.0, 0.0, 1.00, 1.00),
        (0.48, -3.0, 0.0, 0.0, 1.00, 1.00),
        (0.64, 3.0, 0.0, 0.0, 1.00, 1.00),
        (0.82, -1.0, 0.0, 0.0, 1.00, 1.00),
        (1.00, 0.0, 0.0, 0.0, 1.00, 1.00),
    ),
}


_TRANSIENT_FRAMES: Final[dict[str, str]] = {
    "INTERACTION": "interaction",
    "WAKE": "interaction",
    "MESSAGE": "interaction",
    "WORKING": "working",
    "ATTENTION": "interaction",
    "SUCCESS": "success",
    "ERROR": "idle",
    "GARBLED": "interaction",
}


_TIMING_CURVES: Final[dict[str, tuple[float, float, float, float]]] = {
    # CSS timing functions (cubic-bezier), applied between each pair of keyframes as CSS does.
    "INTERACTION": (0.2, 0.8, 0.2, 1.0),
    "WAKE": (0.2, 0.8, 0.2, 1.0),
    "MESSAGE": (0.2, 0.8, 0.2, 1.0),
    "WORKING": (0.36, 0.07, 0.19, 0.97),
    "SUCCESS": (0.36, 0.07, 0.19, 0.97),
    "ERROR": (0.36, 0.07, 0.19, 0.97),
}


def _cubic_bezier_progress(
    progress: float,
    control_x1: float,
    control_y1: float,
    control_x2: float,
    control_y2: float,
) -> float:
    bounded = min(1.0, max(0.0, progress))
    if bounded in {0.0, 1.0}:
        return bounded

    def coordinate(parameter: float, first: float, second: float) -> float:
        inverse = 1.0 - parameter
        return (
            3.0 * inverse * inverse * parameter * first
            + 3.0 * inverse * parameter * parameter * second
            + parameter * parameter * parameter
        )

    lower = 0.0
    upper = 1.0
    parameter = bounded
    for _ in range(18):
        measured_x = coordinate(parameter, control_x1, control_x2)
        if abs(measured_x - bounded) <= 1e-7:
            break
        if measured_x < bounded:
            lower = parameter
        else:
            upper = parameter
        parameter = (lower + upper) / 2.0
    return coordinate(parameter, control_y1, control_y2)


def _interpolate(
    keyframes: tuple[tuple[float, float, float, float, float, float], ...],
    progress: float,
    timing_curve: tuple[float, float, float, float],
) -> Pose:
    bounded = min(1.0, max(0.0, progress))
    left = keyframes[0]
    right = keyframes[-1]
    for candidate in keyframes[1:]:
        right = candidate
        if bounded <= candidate[0]:
            break
        left = candidate
    span = right[0] - left[0]
    ratio = 0.0 if span <= 0 else (bounded - left[0]) / span
    ratio = _cubic_bezier_progress(ratio, *timing_curve)
    return Pose(*(left[index] + (right[index] - left[index]) * ratio for index in range(1, 6)))


def base_frame_for_presentation(animation: str, reason_code: str) -> str:
    normalized = animation.upper()
    if normalized == "WORKING" or reason_code == "JOB_RUNNING":
        return "working"
    if normalized == "SLEEP":
        return "blink-closed"
    if normalized == "DRAG":
        return "interaction"
    return "idle"


def sample_motion(motion: str, elapsed_ms: float, *, base_frame: str = "idle") -> MotionSample:
    normalized = motion.upper()
    if normalized == "BLINK":
        if elapsed_ms >= MOTION_DURATIONS_MS[normalized]:
            return MotionSample(base_frame, done=True)
        if elapsed_ms < 1200:
            frame = "blink-open"
        elif elapsed_ms < 1650:
            frame = "blink-closed"
        elif elapsed_ms < 2250:
            frame = "blink-open"
        elif elapsed_ms < 2500:
            frame = "blink-closed"
        else:
            frame = "blink-open"
        return MotionSample(frame)

    duration = MOTION_DURATIONS_MS.get(normalized)
    if duration is None:
        return MotionSample(base_frame, done=True)
    if elapsed_ms >= duration:
        return MotionSample(base_frame, done=True)

    # The success shake lasts 1100 ms, its face stays until 1400 ms.
    transform_duration = 1100 if normalized == "SUCCESS" else duration
    transform_progress = min(max(elapsed_ms, 0.0), transform_duration) / transform_duration
    transform_name = "INTERACTION" if normalized in {"ATTENTION", "GARBLED"} else normalized
    pose = _interpolate(
        _TRANSFORM_KEYFRAMES[transform_name],
        transform_progress,
        _TIMING_CURVES[transform_name],
    )
    return MotionSample(_TRANSIENT_FRAMES[normalized], pose)
