"""An opt-in guard *before* beta.8 fish search / dead-end handling.

A missing line is not evidence of steps. Never change the native pond preset,
or let the marked-road fish filter leak into the unmarked pond variant.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

import cv2
import numpy as np

from maapetit.agent import personal
from maapetit.agent.img_types import Frame
from maapetit.agent.navigation.line_contour import LineContour2DPlan
from maapetit.agent.navigation.summit import forward_progress

_ROUTE = dict(mode="fishing_summit", line_count="single", fish_side="both",
              station_sign="none", end_sign="none", detection="distance")


def is_pond_route(options: dict[str, Any]) -> bool:
    return (not options.get("ring") and not options.get("right_lane")
            and all(options.get(k) == v for k, v in _ROUTE.items()))


def pond_options(options: dict[str, Any]) -> dict[str, Any]:
    """Retain the plan identity and diagnostics. Disable *all* marked gates."""
    return dict(options, marked_route=False, summit=False, station_mode=False)


def tuning(name: str, default: float, low: float, high: float) -> float:
    if not is_pond_route(personal.options()):
        return default
    return float(personal.number(name, default, low, high))


def end_frames(model: str, default: int) -> int:
    # The original v4 model confirms in two ticks, v6 and v7 in three.
    fallback = 2 if model == "v4" else default
    return int(tuning("pond_end_frames", fallback, 2, 9))


def _row_peaks(values):
    indexes = np.flatnonzero(values)
    return indexes[np.r_[True, np.diff(indexes) > 4]] if len(indexes) else indexes


def _row_series(values, minimum: int) -> bool:
    """Repeated edges at plausible projected spacing; not a single path stripe."""
    starts = _row_peaks(values)
    count = 1
    for gap in np.diff(starts):
        if 9 <= gap <= 44:
            count += 1
            if count >= minimum:
                return True
        elif gap > 44:
            count = 1
    return False


def _treads(strip: Frame) -> bool:
    hsv = cv2.cvtColor(strip, cv2.COLOR_BGR2HSV)
    wood = cv2.inRange(hsv, np.array([5, 45, 45],np.uint8), np.array([36, 255, 255],np.uint8))
    if np.count_nonzero(wood) < .35 * wood.size:
        return False
    gray = cv2.cvtColor(strip, cv2.COLOR_BGR2GRAY)
    dy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    # Repeated same-sign edges; two sides of one plank do not count as two.
    return any(_row_series((gradient > 48).mean(axis=1) > .44, 4) for gradient in (dy, -dy))


def stair_evidence(frame: Frame) -> str:
    """Read normalized 1280×720 pixels near the route, not the side ponds or avatar.

    Downward stairs may be occluded by the lip: require a white path on
    the far bank, a visible rear lane, a break, and matched wooden posts.
    """
    if frame.shape[:2] != (720, 1280):
        frame = cv2.resize(frame, (1280, 720))
    strip = frame[85:307, 610:670, :3]
    if _treads(strip):
        return "上行"
    hsv = cv2.cvtColor(frame[105:625, 490:790, :3], cv2.COLOR_BGR2HSV)
    lane = cv2.inRange(hsv[:, 112:188], np.array([0, 0, 172],np.uint8), np.array([179, 60, 255],np.uint8))
    white = ((lane > 0).sum(axis=1) >= 6)
    far = np.flatnonzero(white[:193])
    rear = np.flatnonzero(white[370:])
    if len(far) < 42 or len(rear) < 30 or (far[0] < 3 and far[-1] >= 190):
        return ""
    # A bright path between two fences is still just a path. Require both
    # a substantial gap and a sparse centre, not a one-row paint break.
    middle = white[193:370]
    if middle.mean() > .45 or np.diff(np.r_[192, np.flatnonzero(middle) + 193, 370]).max() < 25:
        return ""
    wood = cv2.inRange(hsv[:214], np.array([5, 45, 25],np.uint8), np.array([37, 255, 234],np.uint8))
    # Side posts must be paired at the same height. A path without the
    # repeated rounded caps of the handrails is not a down stair.
    def posts(start: int):
        band = wood[:, start:start+74]
        cover = np.count_nonzero(band, axis=1)
        if np.count_nonzero((cover > 11) & (cover < 48)) < 52:
            return np.empty(0, dtype=int)
        light = hsv[:214, start:start+74, 2]
        dy = cv2.Sobel(light, cv2.CV_32F, 0, 1, ksize=3)
        return _row_peaks(((dy > 65) & (band > 0)).sum(axis=1) >= 8)

    left, right = posts(12), posts(214)
    if len(left) >= 3 and len(right) >= 3:
        # Match at least three caps at a consistent projected tilt. Small
        # view skew is normal, staggered or one-sided railings are not.
        offsets = right[None, :] - left[:, None]
        for tilt in range(-7, 8):
            paired = np.zeros(len(wood), dtype=bool)
            paired[left[np.any(np.abs(offsets - tilt) <= 2, axis=1)]] = True
            if _row_series(paired, 3):
                return "下行"
    return ""


@dataclass
class PondStairs:
    """One state per run. Timers are safety caps, never proof of success."""
    up: float
    down: float
    total: float
    stall: float
    frames: int
    progress_px: float
    phase: str = ""
    first: float = 0.
    segment: float = 0.
    last_motion: float = 0.
    progress: float = 0.
    stable: int = 0
    previously_aligned: bool = False
    candidate: str = ""
    candidate_since: float = 0.
    platform: bool = False
    previous: Frame | None = None
    reason: str = ""

    @classmethod
    def for_run(cls, options: dict[str, Any]) -> PondStairs | None:
        if not is_pond_route(options) or options.get("wood_stairs", True) is not True:
            return None
        def num(key, default, lo, hi):
            value = options.get(key)
            return value if type(value) in (int, float) and lo <= value <= hi else default
        return cls(num("stair_up", 4., 1, 10), num("stair_down", 5., 1, 10),
                   num("stair_total", 14., 3, 24), num("stall", 1.5, .3, 6),
                   int(num("frames", 3, 2, 8)), num("stair_progress", 60, 30, 200))

    def step(self, runtime, adapter, patrol, frame: Frame, plan: LineContour2DPlan, now: float
             ) -> Literal["pass", "wait", "walk", "stop"]:
        aligned = plan.found and plan.dist_to_line_px <= 46 and abs(plan.bearing_deg) <= 15
        runway = aligned and not plan.at_dead_end and plan.reach_px >= 190
        if not self.phase:
            # Do not suspend fishing for distant stairs, a generic line loss
            # or while the normal planner is aligning to a turn.
            eligible = (aligned or ((not plan.found or plan.at_dead_end) and self.previously_aligned))
            self.previously_aligned = aligned
            if not eligible or patrol.pivoting or patrol.at_corner:
                self.candidate = ""
                return "pass"
            signal = stair_evidence(frame)
            # The contour planner may lock onto the opposite line over a
            # descent. Only a confirmed gap with paired rails may override
            # its long runway; distant ascending treads are not enough.
            if not signal or (runway and signal != "下行"):
                self.candidate = ""
                return "pass"
            patrol.stop_walk(adapter)
            patrol.sync_sprint(runtime, adapter, frame, now, want=False)
            if not self.candidate:
                self.candidate_since = now
            if now - self.candidate_since >= self.stall:
                self.reason = "木梯入口朝向反复变化，已停车等待检查。"
                runtime.log(self.reason)
                personal.capture_failure([], self.reason)
                return "stop"
            if self.candidate != signal:
                self.candidate = signal
                self.previously_aligned = True
                personal.trace(f"木梯 · {signal}候选，停车复核")
                runtime.sleep(.08)
                return "wait"
            self.phase, self.candidate = signal, ""
            self.first = self.segment = self.last_motion = now
            self.progress, self.stable, self.platform = 0., 0, False
            self.previous = None
            runtime.log(f"木梯 · 确认{signal}，保持步行，暂停找鱼与掉头。")

        # A succession of short landings does not reset the overall clock.
        patrol.stop_walk(adapter)
        if self.previous is not None:
            shift = forward_progress(self.previous, frame)
            if shift >= 2:
                self.last_motion = now
                self.progress += shift
        self.previous = None
        elapsed, still = now - self.first, now - self.last_motion
        cap = self.up if self.phase == "上行" else self.down
        if elapsed >= self.total:
            self.reason = f"木梯连续通行达总上限 {elapsed:.1f}s，未稳定归线"
        elif still >= self.stall:
            self.reason = f"木梯{self.phase}未确认前进 {still:.1f}s，已松键"
        elif now - self.segment >= cap:
            self.reason = f"木梯{self.phase}超过本段上限 {cap:g}s，未稳定归线"
        elif plan.found and not plan.at_dead_end and plan.reach_px >= 90 and (
                abs(plan.bearing_deg) > 32 or plan.dist_to_line_px > 80):
            self.reason = f"木梯路线偏离：偏移 {plan.dist_to_line_px:.0f}px，航向 {plan.bearing_deg:+.1f}°"
        if self.reason:
            runtime.log(self.reason)
            personal.capture_failure([], self.reason)
            return "stop"

        signal = stair_evidence(frame)
        advanced = self.progress >= self.progress_px
        # A short white landing can coexist with the next visible flight.
        # Arm only from an aligned, *observed* lane. Charge the next segment
        # on a later frame after its tip has gone by, never on a repeated
        # static view, and never relax the continuous total deadline.
        if self.platform and signal and not runway and advanced and still < .5:
            self.segment, self.phase = now, signal
            self.progress, self.platform, self.stable = 0., False, 0
            runtime.log(f"木梯 · 通过短平台，进入下一段{signal}，总计时不重置。")
        elif advanced and aligned and plan.reach_px >= 80 and not plan.at_dead_end:
            self.platform = True
        # Never accept a far lane at the top of the screen as a landing.
        if runway and advanced and not signal:
            self.stable += 1
            if self.stable >= self.frames:
                self.phase = ""
                patrol.missing_ticks = patrol.dead_end_ticks = 0
                patrol.straight_ticks = 0
                self.previously_aligned = True
                runtime.log(f"木梯 · {elapsed:.1f}s 后连续 {self.stable} 帧确认白线，恢复鱼塘巡逻。")
                return "pass"
            runtime.sleep(.06)
            return "wait"
        self.stable = 0
        personal.trace(f"木梯{self.phase} · 前进 {self.progress:.0f}px · 本段 {now-self.segment:.1f}/{cap:g}s"
                       f" · 总计 {elapsed:.1f}/{self.total:g}s · 无位移 {still:.1f}s", periodic=True)
        if runtime.stopped or personal.test_expired():
            return "stop"
        self.previous = frame
        # Only the time left in this segment may be spent on a W pulse.
        # Unlike continuous walking this also releases W during inference.
        duration = min(.22, cap - (now - self.segment), self.total - elapsed, self.stall - still)
        try:
            patrol.start_walk(adapter)
            adapter.wait(duration, restore=False)
            patrol.walk_seconds += duration
        finally:
            patrol.stop_walk(adapter)
        return "walk"
