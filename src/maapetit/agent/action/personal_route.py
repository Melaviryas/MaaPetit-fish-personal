"""White-line 2D Pure Pursuit inland-lake auto-fishing state machine for 《星布谷地》(Petit Planet).

Combines two high-cohesion subsystems without requiring inland water segmentation:
1. `plan_white_line_contour_2d` (`maapetit.agent.navigation.line_contour`): continuous
   Pure Pursuit along a 耕种土路 + 绿茵场 white line in top-down view — holds `W`
   continuously, smoothly glides diagonally across shoreline staircases and bends,
   automatically engages `Shift` sprint on verified straight stretches (braking ahead
   of corners, fish sightings, and dead ends), and performs a smooth closed-loop 180°
   turnaround at open route ends.
2. `detect_inland_fish_shadows` + `aim_and_cast_reticle(mode="strict")` + `finish_cast_and_reel`:
   continuously scans the top-down frame for fish shadows / gold-rimmed fish while
   patrolling, slows from sprint to walk when approaching distant fish, stops cleanly
   when a fish enters comfortable cast reach, chains nearby school catches before
   resuming patrol, and enforces a mandatory forward cooldown after cancelled aims.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
import math
from typing import Any, Literal, assert_never
import time as wall_time

import cv2
import numpy as np
import numpy.typing as npt
from maa.custom_action import CustomAction

from maapetit.agent import debug_hud
from maapetit.agent.claim_assist import (
    CollectionAssistVision,
    HudFootprintsClaimState,
    maybe_claim_hud_footprints,
)
from maapetit.agent.navigation.summit import BankReview, Recenter, SummitGuard, lane_heading, summit_plan
from maapetit.agent import personal, pond_preview
from maapetit.agent.navigation.pond_stairs import is_pond_route, pond_options
from maapetit.agent.navigation.summit import EndApproach, reverse_lock, safe_bank, bank_geometry
from maapetit.agent.client_config import parse_custom_param
from maapetit.agent.coastal_ai import get_fish_detector
from maapetit.agent.coastal_vision import (
    COAST_RED_LINE_ROI,
    AimResult,
    CoastalAdaptiveTracker,
    CoastalVision,
    FishShadow,
    aim_and_cast_reticle,
    detect_runtime_reticle,
    match_fish_shadow,
    normalize_fish_target_quality,
    reacquire_nearby_fish,
    resolve_coastal_cast_strategy,
)
from maapetit.agent.daily.exploration import DialogueDetector
from maapetit.agent.daily.runtime import Runtime
from maapetit.agent.fishing_shared import (
    CastCaught,
    CastDurationReached,
    CastEscaped,
    CastMiss,
    CastNetworkFailed,
    CastNetworkRecovered,
    CastReelOutcome,
    CastReelPolicy,
    CastStamina,
    CastStopped,
    FallbackEatBlocked,
    FallbackEatStopped,
    FallbackEatUnconfirmed,
    FishingModeConfig,
    StaminaExhausted,
    check_network_guard,
    ensure_stamina,
    finish_cast_and_reel,
    try_fallback_eat,
)
from maapetit.agent.fishing_stats import FishingSessionTracker
from maapetit.agent.fishing_stop import (
    FishingStopController,
    format_stop_reason_tag,
    parse_fishing_stop_policy,
)
from maapetit.agent.fishing_vision import (
    CENTER_TOAST_ROI,
    MULTIPLAYER_VITALITY_EXHAUSTED_KEYWORDS,
    FishingVision,
    dismiss_fishing_blocking_popup,
    ensure_fishing_rod_equipped,
    finish_catch_dialogue,
    format_harvest_summary,
    has_fishing_blocking_popup_cue,
    inspect_catch_toast_rarity,
    is_cast_line_active,
    is_idle_hud,
    make_idle_hud_ready_fn,
    make_pre_eat_ready_fn,
    recognize_catch_info,
    retract_cast_and_wait,
    retract_if_line_still_active,
    run_reel_loop,
)
from maapetit.agent.food_vision import FoodVision, dismiss_overeat_confirm, perform_safe_eat
from maapetit.agent.game_keys import Binding
from maapetit.agent.game_view import DisplayProfile
from maapetit.agent.img_types import Frame
from maapetit.agent.inland_ai import InlandSegmenterAI, InlandSegResult, get_inland_segmenter
from maapetit.agent.navigation.right_lane import RightLane, on_right_bank
from maapetit.agent.navigation.marked_route import (
    MarkedStation, NaturalEnd, RouteSign, StationApproach, marked_view, requested_sign, route_mask, stair_ahead,
)
from maapetit.agent.inland_fishing_vision import (
    route_rejection,
    INLAND_AI_CONF_FISH,
    INLAND_AI_ESCAPE_CONF_FISH,
    SKIP_ZONE_OUT_OF_RANGE_TTL_S,
    SKIP_ZONE_TTL_S,
    SkipZone,
    detect_inland_bobber,
    detect_inland_bobber_ripple,
    detect_inland_fish_shadows,
    filter_castable_inland_fishes,
    pond_decision, summit_targets,
    infer_cancel_hint,
    inland_cancel_cooldown_s,
    is_fish_separated_by_land_barrier,
    is_ready_to_cast_inland,
    shift_skip_zones,
)
from maapetit.agent.navigation.beacon_nav import SPRINT_GLOW_ROI, VK_LSHIFT, _is_sprinting
from maapetit.agent.navigation.summit import forward_progress
from maapetit.agent.navigation.stations import RestartBudget, Stations, facing_keys, ring_plan, row_center
from maapetit.agent.navigation.controller import ForegroundInput, relative_camera
from maapetit.agent.navigation.line_contour import (
    LineContour2DPlan,
    plan_white_line_contour_2d,
    should_white_line_sprint,
    smooth_white_line_turnaround,
    white_line_steer_step,
)
from maapetit.agent.navigation.line_route import (
    ensure_walk_mode,
    light_zh,
    pitch_to_top_down,
    release_binding,
)
from maapetit.agent.navigation.models import NavigationError
from maapetit.agent.network_recovery import (
    NetworkFatal,
    NetworkOk,
    NetworkReconnectGuard,
    NetworkRecovered,
    NetworkStopped,
)
from maapetit.agent.registration import agent_action
from maapetit.agent.task_control import active_clock, active_session, task_time
from maapetit.agent.white_line_vision import (
    GAME_DEFAULT_SUNRISE_H,
    GAME_DEFAULT_SUNSET_H,
    LineLight,
    LineRouteView,
    game_hour_now,
    line_light,
    observe_line_route,
    parse_sun_hours,
    set_line_light,
)

PATROL_TICK_S: float = 0.12
STEP_UNIT_S: float = 0.24
FISH_CONFIRM_SETTLE_S: float = 0.12
FISH_CONFIRM_MATCH_PX: float = 95.0
ESCAPE_CHECK_AFTER_S: float = 2.6
ESCAPE_EMPTY_CHECK_AFTER_S: float = 11.5
ESCAPE_STALE_CHECK_AFTER_S: float = 7.5
ESCAPE_CHECK_INTERVAL_S: float = 0.35
ESCAPE_CHECK_RADIUS_PX: float = 105.0
ESCAPE_STALE_RADIUS_PX: float = 75.0
ESCAPE_APPROACHING_MAX_RADIUS_PX: float = 165.0
ESCAPE_APPROACHING_MIN_STEP_PX: float = 12.0
ESCAPE_MISS_STREAK: int = 3
ESCAPE_EMPTY_MISS_STREAK: int = 5
ESCAPE_MIN_WATER_PX_FOR_EMPTY: int = 10000
RECAST_SEARCH_RADIUS_PX: float = 300.0
MAX_CHAINED_SCHOOL_CATCHES: int = 5
MAX_MISSING_LINE_TICKS: int = 12
MAX_TURNAROUND_STREAK: int = 2
DEAD_END_CONFIRM_TICKS: int = 2
SHORE_APPROACH_MAX_PULSES: int = 6
SHORE_APPROACH_FIRST_PULSE_S: float = 0.36
SHORE_APPROACH_PULSE_S: float = 0.24
SHORE_APPROACH_SETTLE_S: float = 0.04
SHORE_AIRWALL_STALL_PX: float = 9.0
SHORE_AIRWALL_CONFIRM_STREAK: int = 2
SHORE_ALREADY_AT_EDGE_PX: float = 90.0
SHORE_APPROACH_MAX_DISPLACEMENT_PX: float = 220.0
SHORE_APPROACH_MAX_LINE_DIST_PX: float = 290.0
SHORE_APPROACH_CLOSE_FISH_PX: float = 155.0
SHORE_RETURN_FIRST_PULSE_S: float = 0.34
SHORE_RETURN_PULSE_S: float = 0.22
SHORE_RETURN_DONE_LINE_DIST_PX: float = 55.0
_OPPOSITE_MOVE_KEY: dict[str, str] = {
    "left": "right",
    "right": "left",
    "forward": "backward",
    "backward": "forward",
}
_LSHIFT_BINDING = Binding("key", VK_LSHIFT)

_INLAND_MODE_CONFIG = FishingModeConfig(
    mode_label="鱼塘自动钓鱼",
    pitch_steps=7,
    pitch_dy=200,
    pitch_settle_s=0.10,
)

_INLAND_CAST_REEL_POLICY = CastReelPolicy(
    unconfirmed_cast_log_fmt="第 {cast_idx} 次抛竿未确认入水，继续沿白线巡逻。",
    escaped_retract_log_fmt="第 {cast_idx} 竿落点附近鱼影已游走，提前收竿重寻。",
    incomplete_reel_log_fmt="第 {cast_idx} 竿收线未完成（{reel_outcome}），继续沿白线巡逻。",
    red_line_bounds=COAST_RED_LINE_ROI,
)


def _safe_is_sprinting(frame: Frame) -> bool:
    if frame.ndim != 3 or frame.size == 0:
        return False
    rx, ry, rw, rh = SPRINT_GLOW_ROI
    if frame.shape[0] < ry + rh or frame.shape[1] < rx + rw:
        return False
    return bool(_is_sprinting(frame))


@dataclass(frozen=True)
class InlandLakeFishingResult:
    succeeded: bool
    catches: int
    casts: int
    eats: int
    grid_steps: int
    stop_reason: str


@dataclass
class _SessionCounters:
    casts: int = 0
    catches: int = 0
    eats: int = 0
    gold_catches: int = 0
    new_catches: int = 0
    aim_cancels: int = 0
    timeouts: int = 0
    stop_reason: str = ""


@dataclass(frozen=True)
class _FishAttemptOutcome:
    status: Literal["caught", "cancelled", "miss", "stop", "stopped", "network_recovered", "network_failed"]
    cancel_reason: str | None = None


@dataclass(frozen=True)
class _ShoreApproachResult:
    target: FishShadow | None
    frame: Frame
    keys: tuple[str, ...]
    moved_pulses: int
    cum_dx: float
    cum_dy: float
    hit_airwall: bool


def _measure_ground_shift_px(prev_frame: Frame, cur_frame: Frame) -> tuple[float, float]:
    """Measure signed world shift `(dx, dy)` in 1280×720 px via phase correlation (excluding HUD & player)."""
    if prev_frame.ndim < 2 or cur_frame.ndim < 2 or prev_frame.shape[:2] != cur_frame.shape[:2]:
        return (0.0, 0.0)
    h, w = prev_frame.shape[:2]
    y0, y1 = int(round(h * 120.0 / 720.0)), int(round(h * 600.0 / 720.0))
    x0, x1 = int(round(w * 200.0 / 1280.0)), int(round(w * 1080.0 / 1280.0))
    if y1 <= y0 + 20 or x1 <= x0 + 20:
        return (0.0, 0.0)

    def _prep(img: Frame) -> npt.NDArray[np.float32]:
        crop = img[y0:y1, x0:x1]
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
        small = cv2.resize(gray, (440, 240), interpolation=cv2.INTER_AREA).astype(np.float32)
        # Mask out the center player body so running-in-place leg/hair animation doesn't read as motion.
        med = float(np.median(small))
        small[92:182, 182:258] = med
        return small

    p1 = _prep(prev_frame)
    p2 = _prep(cur_frame)
    win = cv2.createHanningWindow((440, 240), cv2.CV_32F)
    (sx, sy), response = cv2.phaseCorrelate(p1, p2, window=win)
    if not (math.isfinite(sx) and math.isfinite(sy)) or response < 0.05:
        return (0.0, 0.0)
    scale_x = float(x1 - x0) / 440.0 * (1280.0 / max(1, w))
    scale_y = float(y1 - y0) / 240.0 * (720.0 / max(1, h))
    return (float(sx) * scale_x, float(sy) * scale_y)


def _hold_keys_pulse(adapter: ForegroundInput, keys: tuple[str, ...], duration_s: float) -> None:
    """Simultaneously hold 1–2 logical movement bindings for `duration_s`, always releasing cleanly."""
    if not keys or duration_s <= 0.0:
        return
    adapter.check()
    bindings = [adapter.bindings.get(k) for k in keys]
    held: list[Binding] = []
    try:
        for b in bindings:
            adapter._down(b)
            held.append(b)
        adapter.wait(duration_s, restore=False)
    finally:
        for b in reversed(held):
            release_binding(adapter, b)


def _choose_shore_approach_keys(
    target: FishShadow,
    water_mask: Frame | None = None,
) -> tuple[str, ...]:
    """Choose logical W/A/S/D key(s) pointing from player `(640, 450)` toward the nearest water edge of `target`."""
    aim_x, aim_y = float(target.cx), float(target.cy)
    if water_mask is not None and water_mask.ndim >= 2 and water_mask.size > 0:
        h, w = water_mask.shape[:2]
        for i in range(1, 25):
            t = i / 25.0
            rx = 640.0 + (aim_x - 640.0) * t
            ry = 450.0 + (aim_y - 450.0) * t
            ix = max(0, min(w - 1, int(round(rx * w / 1280.0))))
            iy = max(0, min(h - 1, int(round(ry * h / 720.0))))
            if water_mask[iy, ix] > 0:
                aim_x, aim_y = rx, ry
                break

    dx = aim_x - 640.0
    dy = aim_y - 450.0
    keys: list[str] = []
    if dx < -65.0:
        keys.append("left")
    elif dx > 65.0:
        keys.append("right")
    if not keys or personal.options().get("summit"):
        if dy < -125.0:
            keys.append("forward")
        elif dy > 105.0:
            keys.append("backward")
    if not keys:
        if abs(dx) >= abs(dy):
            keys.append("left" if dx < 0.0 else "right")
        else:
            keys.append("forward" if dy <= 0.0 else "backward")
    return tuple(keys)


def _measure_shore_distance_px(
    target_xy: tuple[float, float],
    water_mask: Frame | None,
    *,
    player_xy: tuple[float, float] = (640.0, 450.0),
) -> float | None:
    """Measure 1280×720 pixel distance from `player_xy` to the first water pixel along the ray to `target_xy`."""
    if water_mask is None or water_mask.ndim < 2 or water_mask.size == 0:
        return None
    h, w = water_mask.shape[:2]
    px, py = float(player_xy[0]), float(player_xy[1])
    tx, ty = float(target_xy[0]), float(target_xy[1])
    total = math.hypot(tx - px, ty - py)
    if total < 1.0:
        return 0.0
    for i in range(1, 33):
        t = i / 32.0
        rx = px + (tx - px) * t
        ry = py + (ty - py) * t
        ix = max(0, min(w - 1, int(round(rx * w / 1280.0))))
        iy = max(0, min(h - 1, int(round(ry * h / 720.0))))
        if water_mask[iy, ix] > 0:
            return total * t
    return None


def _approach_shore_airwall(
    runtime: Runtime,
    adapter: ForegroundInput,
    target: FishShadow,
    frame: Frame,
    *,
    detect_fish: FishDetectorFn,
    plan_line_fn: PlanLineFn,
    target_quality: str,
    skip_zones: list[SkipZone],
    water_mask: Frame | None = None,
    segment_frame: Callable[[Frame], InlandSegResult | None] | None = None,
) -> _ShoreApproachResult:
    """Walk toward the fish/water until bumped against the shoreline air-wall, then reacquire the fish."""
    init_shore_dist = _measure_shore_distance_px((target.cx, target.cy), water_mask)
    if init_shore_dist is not None:
        if init_shore_dist <= SHORE_ALREADY_AT_EDGE_PX:
            return _ShoreApproachResult(target, frame, (), 0, 0.0, 0.0, True)
    elif target.dist_to_player <= SHORE_APPROACH_CLOSE_FISH_PX:
        return _ShoreApproachResult(target, frame, (), 0, 0.0, 0.0, False)

    summit = personal.options().get("summit")
    keys = _choose_shore_approach_keys(target, water_mask=water_mask)
    if summit:
        if not safe_bank(target, water_mask, personal.number("bank_margin",30,10,90)):
            return _ShoreApproachResult(None, frame, (), 0, 0., 0., False)
        keys = ("right" if target.cx > 640 else "left",)
    prev_frame = frame
    exp_x, exp_y = float(target.cx), float(target.cy)
    cum_dx = 0.0
    cum_dy = 0.0
    moved_pulses = 0
    stall_streak = 0
    hit_airwall = False

    for pulse_idx in range(SHORE_APPROACH_MAX_PULSES):
        if runtime.stopped:
            return _ShoreApproachResult(None, prev_frame, keys, moved_pulses, cum_dx, cum_dy, hit_airwall)
        dur = SHORE_APPROACH_FIRST_PULSE_S if pulse_idx == 0 else SHORE_APPROACH_PULSE_S
        if summit:
            remaining = min(personal.number("max_shore",220),personal.number("max_offset",290)) - math.hypot(cum_dx,cum_dy)
            if pulse_idx==0:
                bank = bank_geometry(water_mask,1 if target.cx>640 else -1)
                if bank:
                    remaining = min(remaining,bank[2]-78)
            if remaining < 8 or abs(cum_dy) > 42:
                break
            dur = min(dur,.16,max(.045,remaining/650))
        _hold_keys_pulse(adapter, keys, dur)
        runtime.sleep(SHORE_APPROACH_SETTLE_S)
        cur_frame = runtime.capture()
        if cur_frame is None:
            break
        sdx, sdy = _measure_ground_shift_px(prev_frame, cur_frame)
        step_dist = math.hypot(sdx, sdy)
        prev_frame = cur_frame
        cum_dx += sdx
        cum_dy += sdy
        exp_x += sdx
        exp_y += sdy
        if summit:
            personal.trace(f"靠岸 {pulse_idx+1}：{keys}，画面位移 {sdx:+.0f},{sdy:+.0f}px")
            if segment_frame is not None:
                segment = segment_frame(cur_frame)
                if segment is None or segment.water_px < 2000:
                    break
                if segment is not None:
                    geo = bank_geometry(segment.water_mask, 1 if target.cx>640 else -1)
                    margin = personal.number("bank_margin",30,10,90)
                    if geo is None or geo[0]+margin>450 or geo[1]-margin<450:
                        personal.trace("靠岸中止：失去安全岸线")
                        return _ShoreApproachResult(None,cur_frame,keys,moved_pulses,cum_dx,cum_dy,False)
                    if geo[2] <= 78:
                        moved_pulses += int(step_dist >= SHORE_AIRWALL_STALL_PX)
                        hit_airwall = True
                        break
                    distance = _measure_shore_distance_px((exp_x, exp_y), segment.water_mask)
                    if distance is not None and distance <= SHORE_ALREADY_AT_EDGE_PX:
                        moved_pulses += int(step_dist >= SHORE_AIRWALL_STALL_PX)
                        hit_airwall = True
                        break
        if step_dist < SHORE_AIRWALL_STALL_PX:
            stall_streak += 1
            at_water_edge = False
            if moved_pulses >= 1 and segment_frame is not None:
                seg_now = segment_frame(cur_frame)
                wm_now = seg_now.water_mask if (seg_now is not None and seg_now.water_px >= 2000) else None
                cur_shore_dist = _measure_shore_distance_px((exp_x, exp_y), wm_now)
                at_water_edge = cur_shore_dist is not None and cur_shore_dist <= SHORE_ALREADY_AT_EDGE_PX
            # Pulse 0 often spends most of its duration turning the character 90° from the white-line
            # heading toward the pond; require a confirming stall (or confirmed water-edge contact after
            # already stepping) so we don't falsely abort while still standing on the white line.
            if stall_streak >= SHORE_AIRWALL_CONFIRM_STREAK or at_water_edge:
                hit_airwall = True
                break
            continue
        stall_streak = 0
        moved_pulses += 1
        plan = plan_line_fn(cur_frame)
        if not plan.found or plan.dist_to_line_px > personal.number("max_offset",SHORE_APPROACH_MAX_LINE_DIST_PX):
            break
        if math.hypot(cum_dx, cum_dy) >= personal.number("max_shore",SHORE_APPROACH_MAX_DISPLACEMENT_PX):
            break
        if water_mask is None and math.hypot(exp_x - 640.0, exp_y - 450.0) <= SHORE_APPROACH_CLOSE_FISH_PX:
            break

    if moved_pulses > 0 or hit_airwall:
        runtime.sleep(0.08)
        settled = runtime.capture()
        if settled is not None:
            prev_frame = settled
        if cum_dx != 0.0 or cum_dy != 0.0:
            skip_zones[:] = shift_skip_zones(
                skip_zones, shift_dx=cum_dx, shift_dy=cum_dy, now=task_time.monotonic()
            )
        wall_note = "已贴近水边空气墙" if hit_airwall else f"已向水边靠拢 {moved_pulses} 步"
        runtime.log(f"{wall_note}（累计位移 {int(round(math.hypot(cum_dx, cum_dy)))}px），准备瞄准抛竿。", detail=True)

    if summit:
        # The summit session will re-detect against a fresh water mask before casting.
        return _ShoreApproachResult(None, prev_frame, keys, moved_pulses, cum_dx, cum_dy, hit_airwall)
    fishes = filter_castable_inland_fishes(
        detect_fish(prev_frame),
        target_quality=target_quality,
        skip_zones=skip_zones,
        now=task_time.monotonic(),
    )
    matched = match_fish_shadow(fishes, (exp_x, exp_y), max_distance=185.0, is_gold=target.is_gold)
    if matched is None and fishes:
        ready = [f for f in fishes if is_ready_to_cast_inland(f)]
        matched = ready[0] if ready else fishes[0]
    return _ShoreApproachResult(matched, prev_frame, keys, moved_pulses, cum_dx, cum_dy, hit_airwall)


def _return_to_white_line(
    runtime: Runtime,
    adapter: ForegroundInput,
    approach: _ShoreApproachResult,
    *,
    plan_line_fn: PlanLineFn,
    skip_zones: list[SkipZone],
) -> None:
    """Step cleanly back toward the white line after leaving it to fish from the shoreline air-wall."""
    if (
        runtime.stopped
        or not approach.keys
        or (approach.moved_pulses <= 0 and math.hypot(approach.cum_dx, approach.cum_dy) < 15.0)
    ):
        return
    frame = runtime.capture()
    if frame is None:
        return
    plan = plan_line_fn(frame)
    if plan.found and plan.dist_to_line_px <= SHORE_RETURN_DONE_LINE_DIST_PX:
        return

    back_keys = tuple(_OPPOSITE_MOVE_KEY[k] for k in approach.keys if k in _OPPOSITE_MOVE_KEY)
    if not back_keys:
        return
    max_pulses = min(SHORE_APPROACH_MAX_PULSES + 1, max(2, approach.moved_pulses + 2))
    prev_frame = frame
    cum_dx = 0.0
    cum_dy = 0.0
    stall_streak = 0
    for pulse_idx in range(max_pulses):
        if runtime.stopped:
            break
        dur = SHORE_RETURN_FIRST_PULSE_S if pulse_idx == 0 else SHORE_RETURN_PULSE_S
        _hold_keys_pulse(adapter, back_keys, dur)
        runtime.sleep(SHORE_APPROACH_SETTLE_S)
        nxt = runtime.capture()
        if nxt is None:
            break
        sdx, sdy = _measure_ground_shift_px(prev_frame, nxt)
        prev_frame = nxt
        cum_dx += sdx
        cum_dy += sdy
        nxt_plan = plan_line_fn(nxt)
        if nxt_plan.found and nxt_plan.dist_to_line_px <= SHORE_RETURN_DONE_LINE_DIST_PX:
            break
        if math.hypot(sdx, sdy) < SHORE_AIRWALL_STALL_PX:
            stall_streak += 1
            if stall_streak >= SHORE_AIRWALL_CONFIRM_STREAK:
                break
        else:
            stall_streak = 0
    if cum_dx != 0.0 or cum_dy != 0.0:
        skip_zones[:] = shift_skip_zones(
            skip_zones, shift_dx=cum_dx, shift_dy=cum_dy, now=task_time.monotonic()
        )


FishDetectorFn = Callable[[Frame], list[FishShadow]]
PlanLineFn = Callable[[Frame], LineContour2DPlan]
RouteEndMode = Literal["turnaround", "stop"]


def _normalize_route_end_mode(raw: object) -> RouteEndMode:
    val = str(raw or "turnaround").strip().lower()
    return "stop" if val == "stop" else "turnaround"


def _timed_stop_label(stop_ctrl: FishingStopController) -> str:
    if stop_ctrl.timed_stop() == "no_catch_reached":
        return stop_ctrl.no_catch_reason_label()
    return stop_ctrl.duration_reason_label()


class _ContinuousLinePatrol:
    """Continuous `W` + Pure Pursuit + smart `Shift` sprint controller for white-line routes."""

    def __init__(
        self,
        *,
        plan_fn: PlanLineFn = plan_white_line_contour_2d,
        camera_move_fn: Callable[..., object] | None = None,
        sunrise_h: float = GAME_DEFAULT_SUNRISE_H,
        sunset_h: float = GAME_DEFAULT_SUNSET_H,
    ) -> None:
        self._plan_fn = plan_fn
        self._cam = (lambda *a, **kw: relative_camera(*a, **kw)) if camera_move_fn is None else camera_move_fn
        self._sunrise_h: float = float(sunrise_h)
        self._sunset_h: float = float(sunset_h)
        self._walk_generation = -1
        self.force_sprint = False
        self.walking: bool = False
        self.walk_seconds: float = 0.0
        self.last_bearing_deg: float = 0.0
        self.straight_ticks: int = 0
        self.missing_ticks: int = 0
        self.dead_end_ticks: int = 0
        self.turnaround_streak: int = 0
        self.last_sprint_toggle_at: float = -999.0
        self.last_sprint_stop_at: float = -999.0
        self.last_sprint_frame: Frame | None = None
        self.currently_sprinting: bool = False
        self.pivot_lock_sign: int = 0
        self._pivot_lock_ticks: int = 0

    @property
    def grid_steps(self) -> int:
        return int(round(self.walk_seconds / STEP_UNIT_S))

    def refresh_lighting(self) -> LineLight:
        light = line_light(game_hour_now(), self._sunrise_h, self._sunset_h)
        set_line_light(light)
        return light

    def start_walk(self, adapter: ForegroundInput) -> None:
        session = active_session()
        generation = session.generation if session else 0
        if self.walking and self._walk_generation == generation:
            return
        adapter.check()
        self._walk_generation = generation
        adapter._down(adapter.bindings.get("forward"))
        self.walking = True

    def stop_walk(self, adapter: ForegroundInput) -> None:
        if not self.walking:
            return
        release_binding(adapter, adapter.bindings.get("forward"))
        self.walking = False

    def sync_sprint(
        self,
        runtime: Runtime,
        adapter: ForegroundInput,
        frame: Frame,
        now: float,
        *,
        want: bool,
    ) -> bool:
        if runtime.stopped or frame is self.last_sprint_frame:
            return False
        sprinting_now = _safe_is_sprinting(frame)
        self.currently_sprinting = sprinting_now
        if sprinting_now == want:
            return False
        if want and (now - self.last_sprint_toggle_at) < 1.8:
            return False
        if (not want) and (now - self.last_sprint_stop_at) < 0.40:
            return False
        if not adapter.foreground():
            return False

        sprint_b = adapter.bindings.get("sprint")
        bind = sprint_b if sprint_b.kind == "key" else _LSHIFT_BINDING
        adapter._down(bind)
        try:
            wall_time.sleep(0.04)
        finally:
            release_binding(adapter, bind)
        self.last_sprint_frame = frame
        self.last_sprint_toggle_at = now
        if not want:
            self.last_sprint_stop_at = now
        self.currently_sprinting = want
        runtime.log(f"鱼塘沿线巡逻自动{'开启' if want else '退出'}奔跑。", detail=True)
        return True

    def restore_pitch_quick(self, runtime: Runtime, adapter: ForegroundInput) -> None:
        if personal.options().get("station_mode"):
            return
        pitch_to_top_down(runtime, adapter, steps=3, dy_step=180, camera_move_fn=self._cam)

    def startup(
        self,
        runtime: Runtime,
        adapter: ForegroundInput,
        *,
        align_camera: bool,
    ) -> tuple[bool, str, Frame | None, LineLight]:
        light = self.refresh_lighting()
        pitch_to_top_down(runtime, adapter, camera_move_fn=self._cam)
        if runtime.stopped:
            return (False, "stopped", None, light)
        frame = runtime.capture()
        if frame is None:
            return (False, "empty_frame", None, light)
        ensure_walk_mode(runtime, adapter, frame)

        plan = self._plan_fn(frame)
        # A marked summit end needs the same multi-frame vote even if already underfoot.
        if plan.at_dead_end and personal.options().get("summit"):
            return (True, "", frame, light)
        # If starting sideways or at a dead end, smoothly rotate up to 360° to lock onto a forward ribbon.
        if (not plan.found or plan.at_dead_end or abs(plan.bearing_deg) > 40.0) and align_camera:
            scanned = 0
            self.pivot_lock_sign = (
                (1 if plan.bearing_deg >= 0.0 else -1)
                if (plan.found and not plan.at_dead_end and abs(plan.bearing_deg) > 40.0)
                else 1
            )
            self._pivot_lock_ticks = 0
            while scanned < 24 and not runtime.stopped:
                if plan.found and not plan.at_dead_end and abs(plan.bearing_deg) <= 22.0 and plan.reach_px >= 90.0:
                    break
                if plan.found and not plan.at_dead_end:
                    dx = int(max(-240, min(240, round(plan.bearing_deg * 8.5))))
                    if self.pivot_lock_sign != 0 and abs(plan.bearing_deg) > 40.0 and dx * self.pivot_lock_sign < 0:
                        dx = self.pivot_lock_sign * max(160, abs(dx))
                    if abs(dx) < 30:
                        dx = 30 if plan.bearing_deg >= 0.0 else -30
                else:
                    dx = 210 * (self.pivot_lock_sign if self.pivot_lock_sign != 0 else 1)
                self._cam(runtime.controller, dx, 0)
                runtime.sleep(0.07)
                scanned += 1
                nxt = runtime.capture()
                if nxt is None:
                    return (False, "empty_frame", None, light)
                frame = nxt
                plan = self._plan_fn(frame)
            self.pivot_lock_sign = 0
            self._pivot_lock_ticks = 0
            pitch_to_top_down(runtime, adapter, steps=2, dy_step=160, camera_move_fn=self._cam)

        if not plan.found or plan.at_dead_end:
            runtime.log(
                "未在角色脚下找到白线。鱼塘自动钓鱼需要在鱼塘岸边铺设「耕种土路」并在路中间印上"
                "「印花 → 绿茵场」白线（可铺成环湖闭环，也可沿湖岸铺成往返折返线）；"
                "请站在白线上并确认前方一段不被树冠挡住后重试。"
            )
            return (False, "no_start_line", frame, light)
        if not align_camera and abs(plan.bearing_deg) > 45.0:
            runtime.log("白线没有朝屏幕上方延伸，且未开启自动转镜头：请把镜头转到白线朝前的方向再启动。")
            return (False, "no_camera", frame, light)

        self.last_bearing_deg = plan.bearing_deg
        return (True, "", frame, light)

    def step(
        self,
        runtime: Runtime,
        adapter: ForegroundInput,
        frame: Frame,
        plan: LineContour2DPlan,
        *,
        now: float,
        align_camera: bool,
        loop_at_end: bool,
        has_fish_candidate: bool,
        enable_sprint: bool,
        tick_s: float = PATROL_TICK_S,
    ) -> tuple[Literal["moved", "pivoted", "turned_around", "route_end", "corner_needs_camera", "line_lost"], float]:
        """Execute one continuous Pure Pursuit step; returns `(status, approx_forward_px)`."""
        if plan.at_dead_end:
            self.pivot_lock_sign = 0
            self._pivot_lock_ticks = 0
            self.dead_end_ticks += 1
            self.straight_ticks = 0
            self.sync_sprint(runtime, adapter, frame, now, want=False)
            if self.dead_end_ticks < DEAD_END_CONFIRM_TICKS:
                self.stop_walk(adapter)
                runtime.sleep(0.06)
                return ("pivoted", 0.0)
            self.stop_walk(adapter)
            if loop_at_end:
                if not align_camera:
                    return ("corner_needs_camera", 0.0)
                if self.turnaround_streak >= MAX_TURNAROUND_STREAK:
                    return ("route_end", 0.0)
                self.turnaround_streak += 1
                self.dead_end_ticks = 0
                self.missing_ticks = 0
                self.last_bearing_deg = 0.0
                runtime.log("已到达白线终点，平滑旋转 180° 掉头沿白线往返巡逻。", detail=True)
                smooth_white_line_turnaround(
                    runtime,
                    adapter,
                    plan_fn=self._plan_fn,
                    camera_move_fn=self._cam,
                )
                return ("turned_around", 0.0)
            return ("route_end", 0.0)

        self.dead_end_ticks = 0
        if not plan.found:
            self.pivot_lock_sign = 0
            self._pivot_lock_ticks = 0
            self.missing_ticks += 1
            self.straight_ticks = 0
            self.sync_sprint(runtime, adapter, frame, now, want=False)
            if self.missing_ticks <= 6:
                self.start_walk(adapter)
                adapter.wait(tick_s, restore=False)
                self.walk_seconds += tick_s
                return ("moved", 26.0)
            self.stop_walk(adapter)
            if align_camera and self.missing_ticks <= 10:
                peek_dx = 110 if (self.missing_ticks % 2 == 1) else -140
                self._cam(runtime.controller, peek_dx, 0)
                runtime.sleep(0.07)
                return ("pivoted", 0.0)
            if self.missing_ticks > MAX_MISSING_LINE_TICKS:
                return ("line_lost", 0.0)
            runtime.sleep(0.06)
            return ("pivoted", 0.0)

        self.missing_ticks = 0
        if plan.reach_px >= 120.0:
            self.turnaround_streak = 0

        need_pivot, yaw_dx = white_line_steer_step(plan.bearing_deg, self.last_bearing_deg)
        self.last_bearing_deg = plan.bearing_deg
        if need_pivot:
            if not align_camera:
                self.pivot_lock_sign = 0
                self._pivot_lock_ticks = 0
                self.stop_walk(adapter)
                return ("corner_needs_camera", 0.0)
            if self.pivot_lock_sign == 0:
                self.pivot_lock_sign = 1 if plan.bearing_deg >= 0.0 else -1
                self._pivot_lock_ticks = 0
            self._pivot_lock_ticks += 1
            if yaw_dx * self.pivot_lock_sign < 0:
                yaw_dx = self.pivot_lock_sign * max(160, abs(yaw_dx))
            if self._pivot_lock_ticks >= 18:
                self.pivot_lock_sign = 0
                self._pivot_lock_ticks = 0
            self.stop_walk(adapter)
            self.straight_ticks = 0
            self.sync_sprint(runtime, adapter, frame, now, want=False)
            self._cam(runtime.controller, yaw_dx, 0)
            runtime.sleep(0.055)
            return ("pivoted", 0.0)

        if abs(plan.bearing_deg) <= 32.0:
            self.pivot_lock_sign = 0
            self._pivot_lock_ticks = 0

        self.start_walk(adapter)
        if (
            abs(plan.bearing_deg) <= 10.0
            and abs(plan.preview_bearing_deg) <= 16.0
            and plan.dist_to_line_px <= 75.0
            and plan.reach_px >= 235.0
        ):
            self.straight_ticks += 1
        else:
            self.straight_ticks = 0

        want_sprint = enable_sprint and (self.force_sprint or should_white_line_sprint(
            walking=self.walking,
            plan=plan,
            has_fish_candidate=has_fish_candidate,
            turn_in_place=False,
            stall_ticks=0,
            currently_sprinting=self.currently_sprinting,
            straight_ticks=self.straight_ticks,
        ))
        self.sync_sprint(runtime, adapter, frame, now, want=want_sprint)
        if yaw_dx != 0 and align_camera:
            self._cam(runtime.controller, yaw_dx, 0)
        adapter.wait(tick_s, restore=False)
        self.walk_seconds += tick_s
        approx_px = 52.0 if self.currently_sprinting else 30.0
        return ("moved", approx_px)

    def close(self, adapter: ForegroundInput) -> None:
        self.stop_walk(adapter)
        set_line_light(LineLight())


def _confirm_inland_fish(
    runtime: Runtime,
    candidate: FishShadow,
    detect_fish: FishDetectorFn,
    *,
    target_quality: str,
    skip_zones: list[SkipZone],
) -> tuple[FishShadow, Frame] | None:
    """Confirm a candidate fish shadow on a second settled frame without turning the camera."""
    runtime.sleep(FISH_CONFIRM_SETTLE_S)
    if runtime.stopped:
        return None
    frame2 = runtime.capture()
    if frame2 is None:
        return None
    fishes2 = filter_castable_inland_fishes(
        detect_fish(frame2),
        target_quality=target_quality,
        skip_zones=skip_zones,
        now=task_time.monotonic(),
    )
    matched = match_fish_shadow(
        fishes2,
        (candidate.cx, candidate.cy),
        max_distance=FISH_CONFIRM_MATCH_PX,
        is_gold=candidate.is_gold,
    )
    if matched is None:
        return None
    return (matched, frame2)


def _make_inland_escape_checker(
    detect_fish: FishDetectorFn,
    drop_xy: tuple[int, int] | None,
    *,
    segment_frame: Callable[[Frame], InlandSegResult | None] | None = None,
    detect_fish_with_water: Callable[[Frame, Frame | None], list[FishShadow]] | None = None,
    runtime: Runtime | None = None,
) -> tuple[Callable[[Frame, float, float], bool], Callable[[], None]]:
    """Build `(check_escape, reset_escape)` for `finish_cast_and_reel` on an inland lake.

    Anchors distance measurements on the *actual* floating red-and-white bobber detected in
    `water_mask` whenever available (falling back to `drop_xy`), so even a false-positive reticle
    hit with a drifted `drop_xy` retracts quickly (~3.4–3.8 s) instead of waiting out the full
    bite timeout. Tightens the required proximity radius after `ESCAPE_STALE_CHECK_AFTER_S` so
    unalerted fish lingering ~80–105 px away also retract cleanly.
    """
    no_fish_streak = 0
    last_check_at: float | None = None
    prev_nearest_dist: float | None = None
    anchored_bobber_xy: tuple[int, int] | None = None
    pending_bobber_xy: tuple[int, int] | None = None

    def _reset() -> None:
        nonlocal no_fish_streak, prev_nearest_dist
        no_fish_streak = 0
        prev_nearest_dist = None

    ripple_last = float("-inf")

    def _check(frame: Frame, now_b: float, bite_start: float) -> bool:
        nonlocal ripple_last, no_fish_streak, last_check_at, prev_nearest_dist, anchored_bobber_xy, pending_bobber_xy
        if drop_xy is None and anchored_bobber_xy is None and segment_frame is None:
            return False
        elapsed = now_b - bite_start
        if elapsed < ESCAPE_CHECK_AFTER_S:
            return False
        if last_check_at is not None and (now_b - last_check_at) < ESCAPE_CHECK_INTERVAL_S:
            return False
        last_check_at = now_b

        water_mask: Frame | None = None
        water_px = 0
        if segment_frame is not None:
            seg = segment_frame(frame)
            if seg is not None and seg.water_px >= 2000:
                water_mask = seg.water_mask
                water_px = int(seg.water_px)
                if anchored_bobber_xy is None:
                    cand = detect_inland_bobber(frame, water_mask)
                    if cand is not None:
                        near_drop = drop_xy is not None and math.hypot(cand[0] - drop_xy[0], cand[1] - drop_xy[1]) <= 90.0
                        confirmed_static = (
                            pending_bobber_xy is not None
                            and math.hypot(cand[0] - pending_bobber_xy[0], cand[1] - pending_bobber_xy[1]) <= 30.0
                        )
                        if near_drop or confirmed_static:
                            anchored_bobber_xy = cand
                            prev_nearest_dist = None
                            if runtime is not None and drop_xy is not None and not near_drop:
                                runtime.log(
                                    f"实测浮标位置 ({cand[0]},{cand[1]}) 与瞄准落点 ({drop_xy[0]},{drop_xy[1]}) 偏差较大，已改用真实浮标监控脱钩。",
                                    detail=True,
                                )
                        else:
                            pending_bobber_xy = cand

        ref_xy = anchored_bobber_xy if anchored_bobber_xy is not None else drop_xy
        if ref_xy is None:
            return False
        if water_mask is not None and detect_inland_bobber_ripple(frame,water_mask,ref_xy):
            ripple_last = now_b
        if now_b-ripple_last<=1.5:
            _reset()
            return False
        dx0, dy0 = ref_xy
        detected = (
            detect_fish_with_water(frame, water_mask)
            if detect_fish_with_water is not None and water_mask is not None
            else detect_fish(frame)
        )
        if not detected:
            prev_nearest_dist = None
            # Empty detection lacks positive proof of escape (sunset/night or bobber ripples can briefly hide
            # a biting fish); never retract early when water segmentation collapsed, and wait much longer otherwise.
            if segment_frame is not None and water_px < ESCAPE_MIN_WATER_PX_FOR_EMPTY:
                no_fish_streak = 0
                return False
            if elapsed < ESCAPE_EMPTY_CHECK_AFTER_S:
                return False
            no_fish_streak += 1
            return no_fish_streak >= ESCAPE_EMPTY_MISS_STREAK

        nearest_dist = min(math.hypot(f.cx - dx0, f.cy - dy0) for f in detected)
        eff_radius = ESCAPE_STALE_RADIUS_PX if elapsed >= ESCAPE_STALE_CHECK_AFTER_S else ESCAPE_CHECK_RADIUS_PX
        if nearest_dist <= eff_radius:
            no_fish_streak = 0
            prev_nearest_dist = nearest_dist
            return False

        # If a fish just outside the bobber radius is actively swimming closer, give it time to bite.
        approaching = (
            elapsed < ESCAPE_STALE_CHECK_AFTER_S
            and nearest_dist <= ESCAPE_APPROACHING_MAX_RADIUS_PX
            and prev_nearest_dist is not None
            and (prev_nearest_dist - nearest_dist) >= ESCAPE_APPROACHING_MIN_STEP_PX
        )
        prev_nearest_dist = nearest_dist
        if approaching:
            no_fish_streak = 0
            return False
        no_fish_streak += 1
        return no_fish_streak >= ESCAPE_MISS_STREAK

    return (_check, _reset)


def _fish_confirmed_target(
    runtime: Runtime,
    adapter: ForegroundInput,
    coastal_vision: CoastalVision,
    fishing_vision: FishingVision,
    detector: DialogueDetector,
    food_vision: FoodVision,
    adaptive_tracker: CoastalAdaptiveTracker,
    stop_ctrl: FishingStopController,
    network_guard: NetworkReconnectGuard,
    stats_tracker: FishingSessionTracker,
    harvest_counts: Counter[str],
    counters: _SessionCounters,
    skip_zones: list[SkipZone],
    *,
    target: FishShadow,
    target_frame: Frame,
    detect_fish: FishDetectorFn,
    segment_frame: Callable[[Frame], InlandSegResult | None] | None = None,
    detect_fish_with_water: Callable[[Frame, Frame | None], list[FishShadow]] | None = None,
    target_quality: str,
    verify_fish_before_release: bool,
    predictive_lead: bool,
    direct_first_move: bool = False,
    bite_timeout: float,
    reel_timeout: float,
    auto_eat: bool,
    record_harvest: bool,
    footprints_vision: CollectionAssistVision | None,
    footprints_state: HudFootprintsClaimState,
) -> _FishAttemptOutcome:
    """Run strict reticle aim -> cast -> bite wait -> reel -> settle for one confirmed inland fish."""
    exhausted_recoveries = 0
    recast_used = False
    cur_target = target
    cur_frame = target_frame

    def _timed_stop_pending() -> bool:
        return stop_ctrl.timed_stop() is not None

    def _retry_candidates(img: Frame) -> list[FishShadow]:
        return filter_castable_inland_fishes(
            detect_fish(img),
            target_quality=target_quality,
            skip_zones=skip_zones,
            now=task_time.monotonic(),
        )

    gold_tag = "金边高品质" if cur_target.is_gold else ""
    runtime.log(
        f"沿线发现并确认{gold_tag}鱼影（位置 {int(cur_target.cx)},{int(cur_target.cy)}，距 {int(cur_target.dist_to_player)}px），开始闭环瞄准抛竿。",
        detail=True,
    )

    while True:
        if _timed_stop_pending():
            counters.stop_reason = _timed_stop_label(stop_ctrl)
            return _FishAttemptOutcome("stop")

        ocean_side, cancel_dir = infer_cancel_hint(cur_target)
        aim_res: AimResult = aim_and_cast_reticle(
            runtime,
            adapter,
            coastal_vision,
            fishing_vision,
            mode="strict",
            initial_target=cur_target,
            ocean_side=ocean_side,
            cancel_direction=cancel_dir,
            target_quality=target_quality,
            fish_detector=detect_fish,
            tracker=adaptive_tracker,
            abort_check=lambda _frame, _ret: stop_ctrl.timed_stop(),
            verify_fish_before_release=verify_fish_before_release,
            predictive_lead=predictive_lead,
            direct_first_move=direct_first_move,
            unhide_upward_on_miss=True,
        )
        if aim_res.status == "stopped" or runtime.stopped:
            counters.stop_reason = "手动停止"
            return _FishAttemptOutcome("stopped")
        if aim_res.status == "cancelled" and aim_res.cancel_reason in ("duration_reached", "no_catch_reached"):
            counters.stop_reason = _timed_stop_label(stop_ctrl)
            return _FishAttemptOutcome("stop")
        if aim_res.status == "cancelled":
            if personal.options().get("marked_route"):
                personal.options()["_last_cast_cancel"] = aim_res.cancel_reason or "timeout"
            counters.aim_cancels += 1
            reason = aim_res.cancel_reason or "timeout"
            runtime.log(
                f"鱼塘鱼影瞄准未锁定实线（{reason}），已跳过该位置并继续沿白线巡逻。",
                detail=True,
            )
            skip_ttl = SKIP_ZONE_OUT_OF_RANGE_TTL_S if reason == "out_of_range" else SKIP_ZONE_TTL_S
            skip_zones.append((cur_target.cx, cur_target.cy, task_time.monotonic() + skip_ttl))
            return _FishAttemptOutcome("cancelled", cancel_reason=reason)

        loop_outcome: CastReelOutcome
        if aim_res.status == "stamina":
            loop_outcome = CastStamina(frame=aim_res.frame)
        else:
            check_escape, reset_escape = _make_inland_escape_checker(
                detect_fish,
                aim_res.drop_xy,
                segment_frame=segment_frame,
                detect_fish_with_water=detect_fish_with_water,
                runtime=runtime,
            )
            loop_outcome = finish_cast_and_reel(
                runtime,
                adapter,
                fishing_vision,
                detector,
                food_vision,
                policy=_INLAND_CAST_REEL_POLICY,
                bite_timeout=bite_timeout,
                reel_timeout=reel_timeout,
                screenshot_dir=personal.screenshot(),
                record_harvest=record_harvest,
                cast_idx=counters.casts + 1,
                detect_reticle=(
                    (lambda img: detect_runtime_reticle(coastal_vision, runtime, img))
                    if coastal_vision.reticle_ready
                    else None
                ),
                duration_expired_fn=_timed_stop_pending,
                network_guard=network_guard,
                check_escape=check_escape,
                reset_escape=reset_escape,
            )

        if isinstance(loop_outcome, CastStopped) or (runtime.stopped and not isinstance(loop_outcome, CastCaught)):
            counters.stop_reason = "手动停止"
            return _FishAttemptOutcome("stopped")
        if isinstance(loop_outcome, CastNetworkFailed):
            counters.stop_reason = loop_outcome.message
            return _FishAttemptOutcome("network_failed")
        if isinstance(loop_outcome, CastNetworkRecovered):
            return _FishAttemptOutcome("network_recovered")
        if isinstance(loop_outcome, CastDurationReached):
            counters.stop_reason = _timed_stop_label(stop_ctrl)
            return _FishAttemptOutcome("stop")

        if isinstance(loop_outcome, CastStamina):
            eat_res = try_fallback_eat(
                runtime,
                food_vision,
                loop_outcome.frame if loop_outcome.frame is not None else cur_frame,
                auto_eat=auto_eat,
                exhausted_recoveries=exhausted_recoveries,
                reason="抛竿时检测到角色没有力气",
                mode=_INLAND_MODE_CONFIG,
                fishing_vision=fishing_vision,
                adapter=adapter,
                dialogue_detector=detector,
            )
            exhausted_recoveries = eat_res.next_recoveries
            if isinstance(eat_res, FallbackEatStopped) or runtime.stopped:
                counters.stop_reason = "手动停止"
                return _FishAttemptOutcome("stopped")
            if isinstance(eat_res, (FallbackEatBlocked, FallbackEatUnconfirmed)):
                if isinstance(eat_res, FallbackEatUnconfirmed):
                    runtime.log(f"进食后未能确认体力恢复，{_INLAND_MODE_CONFIG.mode_label}安全停止。")
                counters.stop_reason = "体力耗尽"
                return _FishAttemptOutcome("stop")
            counters.eats += eat_res.eaten
            runtime.log("体力已恢复，原地重新确认刚才的鱼影。", detail=True)
            refreshed = reacquire_nearby_fish(runtime, cur_target, _retry_candidates)
            if refreshed is None:
                return _FishAttemptOutcome("miss")
            cur_target, cur_frame = refreshed
            continue

        counters.casts += 1
        if isinstance(loop_outcome, CastCaught):
            counters.catches += 1
            stop_ctrl.note_catch()
            personal.caught(loop_outcome.name)
            if record_harvest and loop_outcome.name:
                harvest_counts[loop_outcome.name] += 1
            if cur_target.is_gold:
                counters.gold_catches += 1
            if loop_outcome.is_new:
                counters.new_catches += 1
            stats_tracker.try_detect_account(runtime)
            stats_tracker.record_catch(
                loop_outcome.name,
                is_gold=cur_target.is_gold,
                rarity=loop_outcome.rarity,
                is_radiant=loop_outcome.is_radiant,
                is_new=loop_outcome.is_new,
                casts=counters.casts,
                eats=counters.eats,
                timeouts=counters.timeouts,
            )
            if loop_outcome.stopped or runtime.stopped:
                counters.stop_reason = "手动停止"
                return _FishAttemptOutcome("stopped")
            if footprints_vision is not None and not runtime.stopped:
                cap = runtime.capture()
                if cap is not None:
                    maybe_claim_hud_footprints(
                        runtime,
                        cap,
                        footprints_vision,
                        footprints_state,
                        adapter=adapter,
                        now_fn=task_time.monotonic,
                    )
            return _FishAttemptOutcome("caught")

        counters.timeouts += 1
        if (
            not recast_used and not personal.options().get("station_mode")
            and not _timed_stop_pending()
            and (isinstance(loop_outcome, CastEscaped) or loop_outcome.frame is not None)
        ):
            refreshed = reacquire_nearby_fish(
                runtime,
                cur_target,
                _retry_candidates,
                first_frame=loop_outcome.frame,
                search_radius_px=RECAST_SEARCH_RADIUS_PX,
            )
            if refreshed is not None:
                recast_used = True
                runtime.log("鱼影游离落点，收竿后原地快速补抛一次。", detail=True)
                cur_target, cur_frame = refreshed
                continue
        skip_zones.append((cur_target.cx, cur_target.cy, task_time.monotonic() + SKIP_ZONE_TTL_S))
        return _FishAttemptOutcome("miss")


def _dismiss_known_pond_popup(runtime: Runtime) -> bool:
    if runtime.stopped or not callable(getattr(runtime, "capture", None)):
        return False
    frame = runtime.capture()
    if frame is None or not has_fishing_blocking_popup_cue(frame):
        return False
    cleared, _ = dismiss_fishing_blocking_popup(runtime, frame, defer_monthly_card_with_skip=True)
    return cleared


def _guard_patrol_frame(
    runtime: Runtime,
    adapter: ForegroundInput,
    patrol: _ContinuousLinePatrol,
    frame: Frame,
    *,
    f_vision: FishingVision,
    fd_vision: FoodVision,
    detector: DialogueDetector,
    net_guard: NetworkReconnectGuard,
    counters: _SessionCounters,
    skip_zones: list[SkipZone],
    auto_eat: bool,
) -> tuple[Literal["ok", "continue", "stop", "stopped", "rod_equip_failed", "network_disconnected"], Frame]:
    """Handle network reconnect, dialogue/popups, vitality limit, and stamina checks on one patrol frame."""
    net_res = check_network_guard(net_guard, runtime, frame, f_vision, adapter)
    match net_res:
        case NetworkOk():
            pass
        case NetworkRecovered():
            patrol.stop_walk(adapter)
            if not ensure_fishing_rod_equipped(runtime, adapter, f_vision):
                return ("rod_equip_failed", frame)
            patrol.restore_pitch_quick(runtime, adapter)
            skip_zones.clear()
            return ("continue", frame)
        case NetworkFatal(message=msg):
            counters.stop_reason = msg
            return ("network_disconnected", frame)
        case NetworkStopped():
            counters.stop_reason = "手动停止"
            return ("stopped", frame)
        case _ as unreachable:
            assert_never(unreachable)

    d_hit = detector.detect(frame)
    if d_hit is not None:
        patrol.stop_walk(adapter)
        if d_hit.kind == "choice" and dismiss_overeat_confirm(runtime, frame):
            refreshed = runtime.capture()
        else:
            runtime.press_key("skip", post_delay=0.45)
            refreshed = runtime.capture()
        return ("continue", refreshed if refreshed is not None else frame)

    if (
        (
            (f_vision.tool_tab_ready or f_vision.rod_action_ready)
            and not is_idle_hud(f_vision, frame)
            and not is_cast_line_active(f_vision, frame)
        )
        or has_fishing_blocking_popup_cue(frame)
    ):
        patrol.stop_walk(adapter)
        cleared, refreshed = dismiss_fishing_blocking_popup(runtime, frame)
        if cleared and refreshed is not None:
            frame = refreshed

    if (
        runtime.find_text(
            MULTIPLAYER_VITALITY_EXHAUSTED_KEYWORDS,
            roi=CENTER_TOAST_ROI,
            frame=frame,
            ignore_case=True,
        )
        is not None
    ):
        counters.stop_reason = "联机生机值已耗尽"
        runtime.log("检测到「联机生机值已耗尽」提示，鱼塘自动钓鱼安全停止。")
        return ("stop", frame)

    stam = ensure_stamina(
        runtime,
        adapter,
        fd_vision,
        frame,
        auto_eat=auto_eat,
        mode=_INLAND_MODE_CONFIG,
        fishing_vision=f_vision,
        dialogue_detector=detector,
    )
    if isinstance(stam, StaminaExhausted):
        patrol.stop_walk(adapter)
        counters.stop_reason = "体力耗尽"
        return ("stop", frame)
    if stam.eats_added > 0:
        patrol.stop_walk(adapter)
    counters.eats += stam.eats_added
    return ("ok", stam.frame)


def _run_confirmed_school_session(
    runtime: Runtime,
    adapter: ForegroundInput,
    patrol: _ContinuousLinePatrol,
    *,
    initial_target: FishShadow,
    initial_frame: Frame,
    water_mask: Frame | None,
    approach_shore: bool,
    segment_frame: Callable[[Frame], InlandSegResult | None],
    plan_frame: Callable[[Frame], LineContour2DPlan],
    detect_fish: FishDetectorFn,
    detect_fish_with_water: Callable[[Frame, Frame | None], list[FishShadow]],
    c_vision: CoastalVision,
    f_vision: FishingVision,
    detector: DialogueDetector,
    fd_vision: FoodVision,
    adaptive_tracker: CoastalAdaptiveTracker,
    stop_ctrl: FishingStopController,
    net_guard: NetworkReconnectGuard,
    tracker: FishingSessionTracker,
    harvest_counts: Counter[str],
    counters: _SessionCounters,
    skip_zones: list[SkipZone],
    target_quality: str,
    verify_fish_before_release: bool,
    predictive_lead: bool,
    direct_first_move: bool = False,
    bite_timeout: float,
    reel_timeout: float,
    auto_eat: bool,
    record_harvest: bool,
    footprints_vision: CollectionAssistVision | None,
    footprints_state: HudFootprintsClaimState,
) -> tuple[Literal["continue", "stop", "stopped", "network_disconnected", "rod_equip_failed"], float]:
    """Approach shoreline air-wall, chain catches in the same pond, then step back onto the white line."""
    cur_target, cur_frame = initial_target, initial_frame
    approach_res: _ShoreApproachResult | None = None
    next_skip_until = 0.0

    summit = personal.options().get("summit")
    if summit:
        personal.options()["_return_key"] = ""
        settled_seg = segment_frame(initial_frame)
        water_mask = settled_seg.water_mask if settled_seg is not None and settled_seg.water_px >= 2000 else None
        state, reason = pond_decision(initial_target, water_mask, [initial_target], approach_shore)
        personal.trace(f"二次确认 {initial_target.dist_to_player:.0f}px：{reason}")
        if state == "skip":
            return ("continue", next_skip_until)
    if approach_shore and (not summit or state == "approach"):
        approach_res = _approach_shore_airwall(
            runtime,
            adapter,
            cur_target,
            cur_frame,
            detect_fish=detect_fish,
            plan_line_fn=plan_frame,
            target_quality=target_quality,
            skip_zones=skip_zones,
            water_mask=water_mask,
            segment_frame=segment_frame,
        )
        if runtime.stopped:
            counters.stop_reason = "手动停止"
            return ("stopped", next_skip_until)
        post_seg = segment_frame(approach_res.frame)
        post_water = post_seg.water_mask if (post_seg is not None and post_seg.water_px >= 2000) else None
        if summit:
            opts = personal.options()
            opts["_return_key"] = next((_OPPOSITE_MOVE_KEY[k] for k in approach_res.keys
                                        if k in ("left", "right")), "")
            seen = detect_fish_with_water(approach_res.frame, post_water)
            accepted = filter_castable_inland_fishes(seen, target_quality=target_quality,
                skip_zones=skip_zones, now=task_time.monotonic())
            same = [f for f in accepted if (initial_target.cx-640)*(f.cx-640)>0]
            ready = summit_targets(same, post_water, False)
            pond_preview.patrol_frame(approach_res.frame,plan_frame(approach_res.frame),post_water,
                                       seen,same,False,"靠岸复核")
            info = "，".join(f"x={f.cx:.0f} {f.dist_to_player:.0f}px "
                            + pond_decision(f,post_water,same,False)[1] for f in seen[:8])
            personal.trace(f"靠岸复核：同侧 {len(same)}，可抛 {len(ready)}。{info or '目标丢失'}")
            if not ready:
                return ("continue", next_skip_until)
            predicted = (initial_target.cx+approach_res.cum_dx, initial_target.cy+approach_res.cum_dy)
            cur_target = match_fish_shadow(ready, predicted, max_distance=125., is_gold=initial_target.is_gold)
            if cur_target is None:
                cur_target = ready[0]
                personal.trace(f"切换同侧可抛目标 x={cur_target.cx:.0f}")
            cur_frame = approach_res.frame
        elif (approach_res.target is None or is_fish_separated_by_land_barrier(approach_res.target, post_water)
                or not is_ready_to_cast_inland(approach_res.target,water_mask=post_water)):
            _return_to_white_line(runtime, adapter, approach_res, plan_line_fn=plan_frame, skip_zones=skip_zones)
            return ("continue", task_time.monotonic() + 1.2)
        else:
            cur_target, cur_frame = approach_res.target, approach_res.frame

    chained = 0
    while chained < MAX_CHAINED_SCHOOL_CATCHES:
        outcome = _fish_confirmed_target(
            runtime,
            adapter,
            c_vision,
            f_vision,
            detector,
            fd_vision,
            adaptive_tracker,
            stop_ctrl,
            net_guard,
            tracker,
            harvest_counts,
            counters,
            skip_zones,
            target=cur_target,
            target_frame=cur_frame,
            detect_fish=detect_fish,
            segment_frame=segment_frame,
            detect_fish_with_water=detect_fish_with_water,
            target_quality=target_quality,
            verify_fish_before_release=verify_fish_before_release,
            predictive_lead=predictive_lead,
            direct_first_move=direct_first_move,
            bite_timeout=bite_timeout,
            reel_timeout=reel_timeout,
            auto_eat=auto_eat,
            record_harvest=record_harvest,
            footprints_vision=footprints_vision,
            footprints_state=footprints_state,
        )
        if outcome.status == "stopped":
            return ("stopped", next_skip_until)
        if outcome.status == "network_failed":
            return ("network_disconnected", next_skip_until)
        if outcome.status == "stop":
            return ("stop", next_skip_until)
        if outcome.status == "network_recovered":
            if not ensure_fishing_rod_equipped(runtime, adapter, f_vision):
                return ("rod_equip_failed", next_skip_until)
            skip_zones.clear()
            patrol.restore_pitch_quick(runtime, adapter)
            break
        if summit and outcome.status in ("cancelled","miss"):
            personal.trace(f"抛竿未获鱼：{outcome.status} {outcome.cancel_reason or ''}，x={cur_target.cx:.0f}")
        if outcome.status == "cancelled":
            next_skip_until = task_time.monotonic() + inland_cancel_cooldown_s(outcome.cancel_reason)
            patrol.restore_pitch_quick(runtime, adapter)
            break
        if outcome.status == "miss":
            next_skip_until = task_time.monotonic() + 1.0
            patrol.restore_pitch_quick(runtime, adapter)
            break

        if personal.options().get("station_mode") or personal.options().get("right_lane") or personal.options().get("marked_route"):
            break
        chained += 1
        patrol.restore_pitch_quick(runtime, adapter)
        if stop_ctrl.check(counters.catches) is not None or stop_ctrl.timed_stop() is not None:
            break
        after_cap = runtime.capture()
        if after_cap is None:
            break
        after_seg = segment_frame(after_cap)
        after_water = after_seg.water_mask if (after_seg is not None and after_seg.water_px >= 2000) else None
        nearby_ready = [
            f
            for f in filter_castable_inland_fishes(
                detect_fish_with_water(after_cap, after_water),
                target_quality=target_quality,
                skip_zones=skip_zones,
                now=task_time.monotonic(),
            )
            if is_ready_to_cast_inland(f, water_mask=after_water)
            and (not personal.options().get("summit") or (f.cx-640)*(initial_target.cx-640) > 0)
        ]
        if summit:
            nearby_ready = summit_targets(nearby_ready, after_water, False)
        if not nearby_ready:
            break
        next_confirmed = _confirm_inland_fish(
            runtime,
            nearby_ready[0],
            detect_fish,
            target_quality=target_quality,
            skip_zones=skip_zones,
        )
        if next_confirmed is None:
            break
        if summit:
            next_seg = segment_frame(next_confirmed[1])
            next_water = next_seg.water_mask if next_seg is not None and next_seg.water_px >= 2000 else None
            if ((next_confirmed[0].cx-640)*(initial_target.cx-640) <= 0
                    or not summit_targets([next_confirmed[0]],next_water,False)):
                personal.trace("同侧连钓复核未通过，结束本轮靠岸")
                break
        cur_target, cur_frame = next_confirmed

    if approach_res is not None and not summit:
        _return_to_white_line(runtime, adapter, approach_res, plan_line_fn=plan_frame, skip_zones=skip_zones)
    return ("continue", next_skip_until)


def run_inland_lake_fishing(
    runtime: Runtime,
    adapter: ForegroundInput,
    params: dict[str, Any],
    *,
    context: Any = None,
    fishing_vision: FishingVision | None = None,
    coastal_vision: CoastalVision | None = None,
    food_vision: FoodVision | None = None,
    dialogue_detector: DialogueDetector | None = None,
    network_guard: NetworkReconnectGuard | None = None,
    observe_route: Callable[[Frame], LineRouteView] = observe_line_route,
    plan_line_fn: PlanLineFn = plan_white_line_contour_2d,
    fish_detector_fn: FishDetectorFn | None = None,
    inland_segmenter: InlandSegmenterAI | None = None,
    stats_tracker: FishingSessionTracker | None = None,
) -> InlandLakeFishingResult:
    """Execute smooth 2D Pure Pursuit white-line inland-lake auto-fishing loop."""
    del observe_route  # retained in signature for backwards compatibility
    f_vision = (
        FishingVision(fullscreen=runtime.display_profile == DisplayProfile.FULLSCREEN)
        if fishing_vision is None
        else fishing_vision
    )
    c_vision = CoastalVision() if coastal_vision is None else coastal_vision
    fd_vision = FoodVision() if food_vision is None else food_vision
    detector = (
        DialogueDetector(vertical_scale_fn=lambda: runtime.capture_vertical_scale)
        if dialogue_detector is None
        else dialogue_detector
    )
    net_guard = (
        NetworkReconnectGuard.from_context(context, params=params)
        if network_guard is None and context is not None
        else (NetworkReconnectGuard() if network_guard is None else network_guard)
    )
    adaptive_tracker = CoastalAdaptiveTracker()

    stop_policy = parse_fishing_stop_policy(params, mode="inland_lake")
    if stop_policy.is_invalid_custom:
        runtime.log("已启用自定义停止条件，但未设置有效的钓获条数或最长执行时长，鱼塘自动钓鱼安全停止。")
        return InlandLakeFishingResult(False, 0, 0, 0, 0, "invalid_custom_stop")
    if not f_vision.bite_ready:
        runtime.log("缺少咬钩图标模板 resource/image/fishing/bite_icon.png，无法启动鱼塘自动钓鱼。")
        return InlandLakeFishingResult(False, 0, 0, 0, 0, "missing_bite_template")
    if not c_vision.reticle_ready:
        runtime.log("缺少抛竿落点指示器模板，无法启动鱼塘自动钓鱼。")
        return InlandLakeFishingResult(False, 0, 0, 0, 0, "missing_reticle_template")

    marked = bool(params.get("marked_route")) and not bool(params.get("ring"))
    # Old v0.5.3 tasks explicitly carry plus/equals; legacy direct calls
    # without either field also retain the original marked-route behaviour.
    station_marks = marked and params.get("station_sign","plus") == "plus"
    end_marks = marked and params.get("end_sign","equals") == "equals"
    natural = NaturalEnd()
    route_lines = 2 if params.get("line_count") == "double" else 1
    bank_right = params.get("fish_side") != "both"
    right_only = not marked and bool(params.get("right_lane")) and not bool(params.get("ring"))
    inland_seg: InlandSegmenterAI | None = (
        inland_segmenter
        if inland_segmenter is not None
        else (get_inland_segmenter(str(params.get("line_model","v7"))) if fish_detector_fn is None else None)
    )
    use_default_plan = plan_line_fn is plan_white_line_contour_2d

    def _segment_frame(img: Frame) -> InlandSegResult | None:
        return inland_seg.segment(img) if inland_seg is not None else None

    def _segment_water_only(img: Frame) -> InlandSegResult | None:
        return inland_seg.segment(img, refine_white_line_cv=False) if inland_seg is not None else None

    patrol_ref: list[_ContinuousLinePatrol] = []

    summit = bool(params.get("summit",False))
    test_mode = params.get("test_mode") if summit else None
    test_turns = 0
    return_started = None
    shore_done = False
    ring = summit and bool(params.get("ring"))
    fixed = summit and not marked and not right_only and bool(params.get("station_mode") or ring) and test_mode != "shore"
    stations = Stations(ring)
    junction_start = None
    tap = personal.number("tap_ms",65,30,160)/1000
    scans_per_side = int(personal.number("scans",3,3 if marked else 1,6))
    combo = params.get("direction_combo","WA/WD")
    turn_limit = personal.number("turn_px",180,35,220)
    slow = max(turn_limit+15,personal.number("slow_px",330,90,385))
    approach_end = EndApproach(max(slow,personal.number("warn_px",400,130,440)),slow,turn_limit)
    exit_walk_until = 0.

    guard = SummitGuard(personal.number("gap",3,.2,12), int(personal.number("frames",3,2,10)),
                        personal.number("stall",1.5,.3,6), int(personal.number("retries",2,0,5)))
    review = BankReview()
    recenter = None
    return_frame = None
    observation = {}
    previous = None
    recovery_frames = []
    turning = False
    right_lane = RightLane()
    mark_station = MarkedStation()
    approach = StationApproach()
    marked_calibration: dict[tuple[str,int,int], CoastalAdaptiveTracker] = {}
    recast_target: FishShadow | None = None
    recast_done = False
    recover_yaw = 0
    previous_shot_side = 0
    road_streak = sign_votes = turns_done = stair_count = 0
    sign_kind = ""
    sign_wait = None
    last_forward = gap_start = None
    last_station_walk = 0.
    pre_failure = None
    anomaly_frame = None
    cast_evidence = None
    marked_align = None

    max_heading = personal.number("heading",8,3,18)
    max_center = personal.number("center_px",32,15,55)
    def _realign(now: float, fallback: str="") -> Recenter:
        # Use the exact same tolerances as the walk gate. A 31 px offset
        # used to be "ready" when stopped but "too far" when moving.
        return Recenter(now+5.,fallback,max_heading,max_center)

    def _marked_view(img: Frame, sr: InlandSegResult | None = None) -> tuple[LineContour2DPlan,LineContour2DPlan,RouteSign | None]:
        data = _segment_frame(img) if sr is None else sr
        return marked_view(route_mask(img, data.white_line_mask if data is not None else None),
                           route_lines, bank_right)

    def _marked_failure(reason: str, frame: Frame, plan: LineContour2DPlan) -> InlandLakeFishingResult:
        counters.stop_reason = reason
        if cast_evidence is not None:
            snap,fish_frame,fail_frame,recorded_plan,cancel = cast_evidence
            personal.capture_failure([(snap,recorded_plan,"异常前"),(fail_frame,recorded_plan,"首次异常"),
                                      (fish_frame,recorded_plan,"目标确认"),(frame,plan,"最终结果")],
                                     f"{cancel}；{reason}")
            runtime.log(f"直线折返：{reason}，保护停止。")
            return InlandLakeFishingResult(False,counters.catches,counters.casts,counters.eats,
                                           patrol.grid_steps,"marked_route_failed")
        events = [(pre_failure if pre_failure is not None else frame,plan,"异常前"),(anomaly_frame if anomaly_frame is not None else frame,plan,"首次异常"),
                  (previous if previous is not None else frame,plan,"复核／恢复"),(frame,plan,"最终结果")]
        personal.capture_failure(events,reason)
        runtime.log(f"直线折返：{reason}，保护停止。")
        return InlandLakeFishingResult(False,counters.catches,counters.casts,counters.eats,
                                       patrol.grid_steps,"marked_route_failed")

    right_turn_centered = False
    right_crossing = False
    right_steer_since: float | None = None

    def _plan_frame(img: Frame, seg_res: InlandSegResult | None = None) -> LineContour2DPlan:
        if marked:
            return _marked_view(img,seg_res)[1]
        if summit:
            sr = _segment_frame(img) if seg_res is None else seg_res
            if ring:
                return ring_plan(img,sr.white_line_mask if sr is not None else None,observation=observation)
            plan = summit_plan(img,sr.white_line_mask if sr is not None else None,observation=observation,turn_px=turn_limit)
            if personal.enabled():
                personal.options()["_end_px"] = observation.get("end_px")
            return plan
        if not use_default_plan:
            return plan_line_fn(img)
        sr = _segment_frame(img) if seg_res is None else seg_res
        wl_m = sr.white_line_mask if (sr is not None and sr.white_line_px >= 600) else None
        pref = patrol_ref[0].pivot_lock_sign if patrol_ref else 0
        return plan_white_line_contour_2d(img, seg_white_line_mask=wl_m, preferred_side_sign=pref)

    detect_fish: FishDetectorFn
    if fish_detector_fn is not None:
        detect_fish = fish_detector_fn
    else:
        if get_fish_detector() is None:
            runtime.log("缺少鱼影识别 ONNX 模型 resource/model/fish/fish_det.onnx，无法启动鱼塘自动钓鱼。")
            return InlandLakeFishingResult(False, 0, 0, 0, 0, "missing_fish_model")
        def detect_fish(img):
            return detect_inland_fish_shadows(img,conf_fish=personal.number("confidence",30,10,90)/100)

    def _detect_fish_with_water(
        img: Frame,
        water_mask: Frame | None = None,
        *,
        for_escape: bool = False,
    ) -> list[FishShadow]:
        if fish_detector_fn is not None:
            return fish_detector_fn(img)
        return detect_inland_fish_shadows(
            img,
            conf_fish=INLAND_AI_ESCAPE_CONF_FISH if for_escape else personal.number("confidence",30,10,90)/100,
            mask_route_line=not for_escape,
            water_mask=water_mask,
            use_inland_seg=(water_mask is None),
        )

    bite_timeout = max(8.0, min(40.0, float(params.get("bite_timeout", 20.0))))
    reel_timeout = max(15.0, min(60.0, float(params.get("reel_timeout", 45.0))))
    auto_eat = bool(params.get("auto_eat", True))
    record_harvest = bool(params.get("record_harvest", True))
    align_camera = not fixed and not marked and bool(params.get("align_camera", True))
    enable_sprint = bool(params.get("enable_sprint", True))
    approach_shore = not ring and bool(params.get("approach_shore", not fixed and not marked))
    target_quality = normalize_fish_target_quality(params.get("target_quality", "all"))
    cast_strategy = resolve_coastal_cast_strategy(params.get("cast_strategy", "center_recheck"))
    route_end_mode = _normalize_route_end_mode(params.get("route_end_mode", "turnaround"))
    max_grid_steps = max(0, int(params.get("max_grid_steps", 0)))
    footprints_vision = CollectionAssistVision() if bool(params.get("auto_claim_footprints", False)) else None
    footprints_state = HudFootprintsClaimState()
    sunrise_h, sunset_h, sun_ok = parse_sun_hours(params.get("sunrise"), params.get("sunset"))
    if not sun_ok:
        runtime.log(
            f"游戏日照设置无效（日出 {params.get('sunrise')!s}，日落 {params.get('sunset')!s}），"
            "按游戏默认日出 07:00、日落 16:00 识别。"
        )

    patrol = _ContinuousLinePatrol(
        plan_fn=_plan_frame,
        camera_move_fn=lambda *a, **kw: relative_camera(*a, **kw),
        sunrise_h=sunrise_h,
        sunset_h=sunset_h,
    )
    patrol_ref.append(patrol)
    patrol.force_sprint = bool(params.get("always_sprint", False))
    counters = _SessionCounters()
    harvest_counts: Counter[str] = Counter()
    skip_zones: list[SkipZone] = []
    skip_fish_until: float = 0.0
    tracker = None if test_mode else (
        FishingSessionTracker(
            "inland_lake",
            record_harvest=record_harvest,
            meta={
                "target_quality": target_quality,
                "route_end_mode": route_end_mode,
                "patrol_profile": "line_contour_2d",
            },
            clock=active_clock(),
        )
        if stats_tracker is None
        else stats_tracker
    )
    stop_ctrl = FishingStopController(stop_policy)

    patrol_name = "直线折返 · 标记路线" if marked else "右侧单线折返" if right_only else "环岛循环" if ring else "直线折返移动测试" if test_mode else "直线折返" if summit else "鱼塘自动钓鱼"

    budget = RestartBudget(int(personal.number("restart_limit",1,1,5)) if params.get("retry_navigation",True) else 0)

    def _restart_navigation(reason: str, *, manual_only=False) -> bool:
        nonlocal recenter, previous, return_frame, junction_start
        session = active_session()
        if not fixed or test_mode or runtime.stopped or session is None or not personal.enabled():
            return False
        patrol.stop_walk(adapter)
        session.release_inputs()
        personal.capture_failure(recovery_frames, reason)
        if not manual_only and budget.request():
            runtime.log(f"{reason}，异常暂停，准备重启巡逻 {budget.used}/{budget.limit}。")
            runtime.sleep(1.)
        else:
            runtime.log(f"{reason}，保持暂停。请站到引导线上并面朝前进方向，再点击继续。")
            try:
                session.pause_for_navigation(reason)
            except OSError as exc:
                runtime.log(f"无法写入暂停标记，停止任务：{exc}")
                return False
            budget.used = budget.stable = 0
        if runtime.stopped:
            return False
        # Only reinitialize tracking. Retain the station, catch counters, timers and end lock.
        previous = return_frame = junction_start = None
        guard.gap = guard.still = None
        guard.extension = 0.
        guard.progress_hits = guard.streak = guard.attempts = guard.marker_frames = 0
        guard.votes.clear()
        approach_end.seen = approach_end.distance = approach_end.missing_since = None
        stations.facing = 0
        stations.corner_votes = 0
        skip_zones.clear()
        counters.stop_reason = ""
        recenter = Recenter(task_time.monotonic()+4., "", personal.number("heading",8,3,18),
                            personal.number("center_px",32,15,55))
        return True

    def _summary(ending: str) -> str:
        reason_tag = "" if ending == "已停止" else format_stop_reason_tag(counters.stop_reason)
        eat_note = f"，自动进食 {counters.eats} 次" if counters.eats > 0 else ""
        fp_note = f"，顺手领足迹 {footprints_state.total_claimed} 项" if footprints_state.total_claimed > 0 else ""
        harvest_summary = format_harvest_summary(
            harvest_counts, counters.catches, fish_rarity=tracker.fish_rarity if tracker else {}
        )
        harvest_note = f"；渔获统计：{harvest_summary}" if harvest_summary else ""
        return (
            f"{patrol_name}{ending}{reason_tag}：沿白线走 {patrol.grid_steps} 步，"
            f"共抛竿 {counters.casts} 次，完成收竿 {counters.catches} 条{eat_note}{fp_note}{harvest_note}。"
        )

    try:
        if not test_mode:
            _dismiss_known_pond_popup(runtime)
            rod_ok = not runtime.stopped and ensure_fishing_rod_equipped(runtime, adapter, f_vision)
            if not rod_ok and _dismiss_known_pond_popup(runtime) and not runtime.stopped:
                rod_ok = ensure_fishing_rod_equipped(runtime, adapter, f_vision)
            if not rod_ok:
                return InlandLakeFishingResult(False,0,0,0,0,"stopped" if runtime.stopped else "rod_equip_failed")

        if not test_mode and footprints_vision is not None and not runtime.stopped:
            init_cap = runtime.capture()
            if init_cap is not None:
                maybe_claim_hud_footprints(
                    runtime,
                    init_cap,
                    footprints_vision,
                    footprints_state,
                    adapter=adapter,
                    now_fn=task_time.monotonic,
                )

        ok, start_reason, start_frame, light = patrol.startup(
            runtime, adapter, align_camera=align_camera
        )
        if not ok:
            if marked and start_frame is not None:
                return _marked_failure("起点未找到所选白线",start_frame,_plan_frame(start_frame))
            if summit and start_frame is not None:
                personal.capture_failure([(start_frame, _plan_frame(start_frame))], "起点未找到双线")
            if start_reason == "empty_frame":
                runtime.log("未获取到游戏画面，鱼塘自动钓鱼停止。")
            return InlandLakeFishingResult(False, 0, 0, 0, 0, start_reason or "no_start_line")

        stop_ctrl.start()
        if tracker is not None:
            tracker.try_detect_account(runtime, frame=start_frame)
        else:
            runtime.log(f"{patrol_name}测试中，不抛竿、不写入渔获统计。")
        end_mode_zh = "终点自动掉头往返" if route_end_mode == "turnaround" else "到达白线终点停止"
        if ring:
            end_mode_zh = "顺时针直角右转"
        quality_zh = {
            "all": "全部鱼影",
            "gold_priority": "优先金边",
            "gold_only": "仅钓金边",
        }.get(target_quality, target_quality)
        sprint_zh = "直道自动奔跑" if enable_sprint else "全程步行"
        if ring:
            sprint_zh = "实验路线步行"
        seg_zh = f"AI 语义分割({inland_seg.backend})" if inland_seg is not None else "纯白线视觉"
        runtime.log(
            f"{patrol_name}已启动（{stop_policy.startup_target_note()}，{quality_zh}，{end_mode_zh}，{sprint_zh}；"
            f"2D 连续沿线追踪 + {seg_zh}，{light_zh(light, sunrise_h, sunset_h)}）。"
        )

        if marked:
            runtime.log(f"路线：{route_lines} 条白线 · {'仅右侧' if bank_right else '两侧'} · "
                        f"{'＋ 定点' if station_marks else '沿途找鱼'} · {'＝ 终点' if end_marks else '自然尽头'} · "
                        f"{'方框检测（测试）' if params.get('detection')=='box' else '距离检测'}。")
        while not runtime.stopped:
            if max_grid_steps > 0 and patrol.grid_steps >= max_grid_steps:
                counters.stop_reason = "达到最大步数上限"
                runtime.log(f"已达到最大步数保护上限（{max_grid_steps} 步），鱼塘自动钓鱼完成。")
                return InlandLakeFishingResult(
                    True, counters.catches, counters.casts, counters.eats, patrol.grid_steps, "max_steps_reached"
                )

            personal.progress(runtime,counters.catches)
            reached_reason = stop_ctrl.check(counters.catches)
            if reached_reason is None and stop_ctrl.timed_stop() is not None:
                reached_reason = _timed_stop_label(stop_ctrl)
            if reached_reason is not None:
                counters.stop_reason = reached_reason
                if test_mode and (test_mode!="route" or marked):
                    counters.stop_reason = "测试超时，未完成目标"
                    runtime.log(counters.stop_reason)
                    personal.capture_failure(recovery_frames,counters.stop_reason)
                    return InlandLakeFishingResult(False,0,0,0,patrol.grid_steps,"test_timeout")
                runtime.log(f"已满足停止条件（{reached_reason}），鱼塘自动钓鱼安全收尾。")
                break

            patrol.refresh_lighting()
            frame = runtime.capture()
            if frame is None:
                return InlandLakeFishingResult(
                    False, counters.catches, counters.casts, counters.eats, patrol.grid_steps, "empty_frame"
                )

            if not test_mode:
                guard_status, frame = _guard_patrol_frame(
                    runtime,
                    adapter,
                    patrol,
                    frame,
                    f_vision=f_vision,
                    fd_vision=fd_vision,
                    detector=detector,
                    net_guard=net_guard,
                    counters=counters,
                    skip_zones=skip_zones,
                    auto_eat=auto_eat,
                )
                if guard_status == "continue":
                    continue
                if guard_status == "stop":
                    break
                if guard_status in ("stopped", "rod_equip_failed", "network_disconnected"):
                    return InlandLakeFishingResult(
                        False, counters.catches, counters.casts, counters.eats, patrol.grid_steps, guard_status
                    )

            now_t = task_time.monotonic()
            seg_res = _segment_frame(frame)
            water_mask = seg_res.water_mask if (seg_res is not None and seg_res.water_px >= 2000) else None
            if marked:
                raw_mask = route_mask(frame)
                if seg_res is not None:
                    center_plan, follow_plan, observed_sign = _marked_view(frame,seg_res)
                    # Segmentation can merge the bar with the sprite. Keep an
                    # independently visible CV crossing, never infer an end.
                    if observed_sign is None or observed_sign.kind=="unknown":
                        cv_center, cv_follow, cv_sign = marked_view(raw_mask,route_lines,bank_right)
                        if cv_sign is not None and cv_sign.kind=="station":
                            center_plan, follow_plan, observed_sign = cv_center, cv_follow, cv_sign
                else:
                    center_plan, follow_plan, observed_sign = marked_view(raw_mask,route_lines,bank_right)
                # Never send a disabled marker into the sign/turn state machine.
                raw_sign = observed_sign
                observed_sign = requested_sign(raw_sign,station_marks,end_marks)
                if not end_marks and not mark_station.side and marked_align is None:
                    tip = natural.observe(frame,raw_mask,center_plan,gap=gap_start is not None)
                    if tip and observed_sign is None:
                        observed_sign = tip
                if station_marks and not mark_station.side and marked_align is None:
                    observed_sign = approach.observe(raw_mask,center_plan,follow_plan,observed_sign,now_t,mark_station.suppress)
                    if approach.hits:
                        # A backed-up crossing takes precedence over apparent
                        # stair gaps, even if the preceding frame lost both rails.
                        gap_start = last_forward = None
                        if approach.hits==1:
                            personal.trace(f"横线预判 y={approach.y:.0f}，{'已确认交叉' if approach.crossing else '等待复核'}")
                        if approach.crossing and approach.first_y<=310 and approach.y-approach.first_y>=65:
                            mark_station.suppress = False
                if not center_plan.found and (approach.crossing or mark_station.suppress):
                    recovered = approach.reacquire(raw_mask,route_lines,bank_right)
                    if recovered is not None:
                        center_plan, follow_plan = recovered
                if marked_align is not None and not center_plan.found and route_lines==1:
                    # Stopped on flat ground: the sprite may break a valid line.
                    # A new live fragment near the feet is required; never steer from a cached pose.
                    c,f,_ = marked_view(raw_mask,1,bank_right,foot_occluded=True)
                    if c.found and c.dist_to_line_px<=65 and c.reach_px>=130:
                        center_plan,follow_plan = c,f
                if mark_station.side and not center_plan.found and marked_align is None:
                    marked_align = _realign(now_t)
                summit_view = follow_plan
            else:
                center_plan = follow_plan = LineContour2DPlan(False,False)
                observed_sign = None
                summit_view = _plan_frame(frame, seg_res=seg_res) if summit else None
            marker = observation.get("marker")
            if right_only and summit_view is not None:
                at_end_zone = marker is not None or summit_view.at_dead_end
                if not at_end_zone and not summit_view.found:
                    right_crossing = True
                if right_crossing and not at_end_zone:
                    if not observation.get("continuous_pair"):
                        summit_view = LineContour2DPlan(False, False)
                    elif guard.gap is None and summit_view.found:
                        right_crossing = False
                if at_end_zone and summit_view.found:
                    right_turn_centered = summit_view.dist_to_line_px <= 32 and abs(lane_heading(summit_view)) <= 6
                elif not at_end_zone:
                    right_turn_centered = False
                if at_end_zone and summit_view.at_dead_end and not right_turn_centered:
                    # Derive a travel axis with the same paired-line detector, without its short
                    # marker-only path. Never take an unverified end from the offset bank lane.
                    from maapetit.agent.navigation.summit import summit_plan as paired_plan
                    axis = paired_plan(frame,seg_res.white_line_mask if seg_res is not None else None,turn_px=-1)
                    if not axis.found:
                        patrol.stop_walk(adapter)
                        counters.stop_reason = "右线折返：双 T 前未确认道路中轴"
                        personal.capture_failure(recovery_frames,counters.stop_reason)
                        return InlandLakeFishingResult(False,counters.catches,counters.casts,counters.eats,
                                                       patrol.grid_steps,"turn_failed")
                    right_turn_centered = axis.dist_to_line_px <= 32 and abs(lane_heading(axis)) <= 6
                    if not right_turn_centered:
                        from dataclasses import replace
                        summit_view = replace(axis, at_dead_end=False)
                summit_view = right_lane.select(summit_view, observation,
                    force_center=at_end_zone or guard.locked or guard.gap is not None or turning or recenter is not None,
                    confirm=guard.confirm)
            phase = "road"
            if not marked and summit_view is not None and recenter is None and not guard.locked and not stations.side:
                phase = approach_end.observe(observation.get("end_px"), now_t, summit_view.found)
                if phase in ("walk","warn","end"):
                    personal.trace(f"终点预判 {phase} 距离 {approach_end.distance:.0f}px",periodic=True)
                if phase in ("wait","lost") and not summit_view.at_dead_end:
                    patrol.stop_walk(adapter)
                    patrol.sync_sprint(runtime,adapter,frame,now_t,want=False)
                    if phase == "lost":
                        counters.stop_reason = "终点附近丢失标记，停止前进"
                        if _restart_navigation(counters.stop_reason):
                            continue
                        personal.capture_failure(recovery_frames+[(frame,summit_view)],counters.stop_reason)
                        return InlandLakeFishingResult(False,counters.catches,counters.casts,counters.eats,
                                                       patrol.grid_steps,"line_lost")
                    runtime.sleep(.08)
                    continue
            if marked:
                assert summit_view is not None
                if center_plan.found and center_plan.reach_px < 195 and observed_sign is None and not mark_station.side:
                    # Approach discontinuities on the midpoint, not along the rail.
                    follow_plan = center_plan
                personal.options()["_route_sign"] = observed_sign.kind if observed_sign else ""
                personal.options()["_route_sign_y"] = observed_sign.y if observed_sign else None
                enough_runway = center_plan.found and center_plan.reach_px >= 135
                if gap_start is not None and route_lines==1:
                    # A short landing is direction evidence, not a new gap budget.
                    enough_runway = (enough_runway and center_plan.reach_px >= 190
                                      and not stair_ahead(frame,center_plan.seed_xy[0]))
                    if center_plan.found and not enough_runway:
                        personal.trace(f"过梯 · 短平台仅复核方向，前向白线 {center_plan.reach_px:.0f}px，"
                                       f"航向 {lane_heading(center_plan):+.1f}°，计时不重置",periodic=True)
                        if abs(lane_heading(center_plan))>max_heading*2 or center_plan.dist_to_line_px>90:
                            patrol.stop_walk(adapter)
                            return _marked_failure(f"短平台朝向或偏移异常：航向 {lane_heading(center_plan):+.1f}°，"
                                                   f"偏移 {center_plan.dist_to_line_px:.0f}px",frame,center_plan)
                road_streak = road_streak+1 if enough_runway else 0
                if not mark_station.side and marked_align is None and not enough_runway and gap_start is None and not center_plan.found and sign_wait is None and not approach.hits:
                    gap_start = last_forward = now_t
                    anomaly_frame = frame
                if gap_start is not None:
                    if road_streak>=guard.confirm:
                        gap_start = last_forward = None
                        stair_count += 1
                        runtime.log(f"过梯 #{stair_count}：已稳定找回连续白线。")
                        previous = None
                        marked_align = _realign(now_t)
                    else:
                        assert last_forward is not None
                        if previous is not None and patrol.walking and forward_progress(previous,frame)>=1.5:
                            last_forward = now_t
                        elapsed = now_t-gap_start
                        pond_preview.patrol_frame(frame,center_plan,water_mask,[],[],False,"过梯 · 直行复核")
                        still = now_t-last_forward
                        if (still>=personal.number("stall",1.5,.3,6) or
                            elapsed>=personal.number("gap",4,.2,12)+personal.number("gap_extension",2,0,5) or
                            (elapsed>=personal.number("gap",4,.2,12) and now_t-last_forward>.5)):
                            patrol.stop_walk(adapter)
                            reason = (f"过梯无位移 {still:.2f}s" if still>=personal.number("stall",1.5,.3,6)
                                      else f"过梯 {elapsed:.2f}s 未识别连续白线，稳定 {road_streak}/{guard.confirm} 帧")
                            return _marked_failure(reason,frame,center_plan)
                        patrol.sync_sprint(runtime,adapter,frame,now_t,want=False)
                        previous = frame
                        patrol.start_walk(adapter)
                        adapter.wait(.12,restore=False)
                        patrol.walk_seconds += .12
                        continue
                if marked_align is not None:
                    patrol.stop_walk(adapter)
                    pond_preview.patrol_frame(frame,follow_plan,water_mask,[],[],False,"停车 · 确认朝向与白线")
                    step,amount = marked_align.observe(follow_plan,now_t,guard.confirm)
                    heading = lane_heading(follow_plan) if follow_plan.found else 0.
                    personal.trace(f"回正 {step} · 白线 {int(follow_plan.found)} · "
                                   f"偏移 {follow_plan.dist_to_line_px:.0f}/{max_center:.0f}px · "
                                   f"朝向 {heading:+.1f}/{max_heading:.0f}° · 稳定 {marked_align.stable}/{guard.confirm}")
                    if step=="stop":
                        if not follow_plan.found:
                            reason = "回正未识别白线"
                        elif follow_plan.dist_to_line_px>max_center:
                            reason = f"回正偏移过大 {follow_plan.dist_to_line_px:.0f}/{max_center:.0f}px"
                        elif abs(heading)>max_heading:
                            reason = f"朝向未对正 {heading:+.1f}/{max_heading:.0f}°"
                        else:
                            reason = f"回正未稳定 {marked_align.stable}/{guard.confirm} 帧"
                        return _marked_failure(reason,frame,follow_plan)
                    if step!="ready":
                        if step=="wait" and not follow_plan.found and previous_shot_side and recover_yaw<10:
                            # Aim slews toward that shore. Undo it in small bounded steps while stopped.
                            patrol._cam(runtime.controller, -previous_shot_side*165, 0)
                            recover_yaw += 1
                        elif step=="yaw":
                            patrol._cam(runtime.controller,int(amount),0)
                        elif step in ("left","right"):
                            _hold_keys_pulse(adapter,(step,),amount)
                        runtime.sleep(.10)
                        continue
                    marked_align = None
                    if cast_evidence is not None:
                        snap,fish_frame,fail_frame,recorded_plan,cancel = cast_evidence
                        personal.capture_failure([(snap,recorded_plan,"异常前"),(fish_frame,recorded_plan,"鱼影复核"),
                                                  (fail_frame,recorded_plan,"抛竿取消"),(frame,follow_plan,"归线完成")],
                                                 str(cancel))
                        cast_evidence = None
                    previous_shot_side = recover_yaw = 0
                    mark_station.ready = max(mark_station.ready, now_t + personal.number("settle",.4,.1,2))
                    previous = None
                if not mark_station.side:
                    mark_station.observe_clear(observed_sign)
                    near = approach.waiting or (observed_sign is not None and observed_sign.y >=
                                                (395 if observed_sign.kind=="station" else 392))
                    current_kind = observed_sign.kind if near and observed_sign is not None else ""
                    if current_kind in ("station","unknown") and mark_station.suppress and not approach.hits:
                        current_kind = ""
                    sign_votes = sign_votes+1 if current_kind and current_kind==sign_kind else int(bool(current_kind))
                    sign_kind = current_kind
                    if station_marks and not current_kind and patrol.walk_seconds-last_station_walk>18.:
                        patrol.stop_walk(adapter)
                        return _marked_failure("连续步行未确认定点或终点，请检查横线铺设",frame,follow_plan)
                    if current_kind:
                        patrol.stop_walk(adapter)
                        patrol.sync_sprint(runtime,adapter,frame,now_t,want=False)
                        if sign_wait is None:
                            sign_wait = now_t
                            anomaly_frame = frame
                        pond_preview.patrol_frame(frame,follow_plan,water_mask,[],[],False,
                            {"station":"＋ 停车确认","end":"＝ 终点确认" if end_marks else "自然尽头复核","unknown":"横线 · 等待复核"}[current_kind])
                        if sign_votes < guard.confirm or current_kind=="unknown":
                            if now_t-sign_wait>=2.2:
                                return _marked_failure("横线未能确认是定点或双横线终点",frame,follow_plan)
                            runtime.sleep(.10)
                            continue
                        sign_wait = None
                        approach.finish()
                        sign_kind,sign_votes = "",0
                        last_station_walk = patrol.walk_seconds
                        if current_kind=="end":
                            if test_mode in ("route","roundtrip") and turns_done:
                                runtime.log(f"仅巡逻完成：定点 {mark_station.count} 个，完成掉头 {turns_done} 次，楼梯找回 {stair_count} 次。")
                                counters.stop_reason = "已到达返程终点"
                                break
                            end_label = "＝ 双横线" if end_marks else "白线自然尽头"
                            if route_end_mode=="stop" and not test_mode:
                                counters.stop_reason = "已到达"+end_label
                                break
                            runtime.log(end_label+"已确认，停车掉头并验证返程白线。")
                            def reverse_plan(img):
                                rev, _, sign = _marked_view(img)
                                if (end_marks and sign is not None and sign.kind=="end" and sign.y>310
                                        or route_lines==1 and (rev.reach_px<160 or rev.dist_to_line_px>48)):
                                    return LineContour2DPlan(False,False)
                                return rev
                            if not reverse_lock(runtime,adapter,patrol._cam,reverse_plan,pitch_to_top_down,
                                                personal.trace,recovery_frames,int(personal.number("lock_frames",4,2,8)),
                                                max_heading,0):
                                view, plan = recovery_frames[-1][:2] if recovery_frames else (frame,follow_plan)
                                return _marked_failure("掉头后未确认返程朝向及连续白线",view,plan)
                            turns_done += 1
                            natural = NaturalEnd()
                            approach = StationApproach()
                            skip_zones.clear()
                            road_streak = 0
                            runtime.log("已确认返程朝向及白线。" + ("只检查新朝向右岸。" if bank_right else "继续检查两岸。"))
                            if test_mode=="endpoint":
                                runtime.log("终点测试：已确认掉头及返程白线。")
                                counters.stop_reason = "已确认返程白线"
                                break
                            mark_station.suppress = True
                            mark_station.clear = 0
                            marked_align = _realign(task_time.monotonic())
                            previous = None
                            continue
                        recast_target, recast_done = None, False
                        mark_station.arrive(now_t,personal.number("station_wait",1,.3,4),bank_right)
                        runtime.log(f"＋ 第 {mark_station.count} 站：" + ("仅检查行进右岸" if bank_right else "依次检查两岸"))
                        skip_zones.clear()
                        if test_mode:
                            mark_station.side = 0
                        marked_align = _realign(now_t)
                        continue
                    if sign_wait is not None:
                        patrol.stop_walk(adapter)
                        if now_t-sign_wait<.45:
                            runtime.sleep(.10)
                            continue
                        sign_wait = None
                    if ((not follow_plan.found and not approach.crossing) or follow_plan.dist_to_line_px>max_center
                            or abs(lane_heading(follow_plan))>max_heading):
                        patrol.stop_walk(adapter)
                        marked_align = _realign(now_t)
                        continue
                    patrol.sync_sprint(runtime,adapter,frame,now_t,want=False)
                    # Along-the-road mode: no station timer or simulated plus.
                    # Brake only for a legal target; confirmation happens after
                    # settling, on fresh frames from the same camera heading.
                    scanning = (not station_marks and not test_mode and road_streak>=guard.confirm
                                and now_t>=skip_fish_until and now_t>=mark_station.ready
                                and center_plan.reach_px>=160 and not natural.blocked)
                    if scanning:
                        side = int(bank_right)
                        axis = center_plan.seed_xy[0]
                        personal.options().update(_route_axis=axis,_route_side=side)
                        seen = _detect_fish_with_water(frame,water_mask=water_mask)
                        pool = [f for f in filter_castable_inland_fishes(seen,target_quality=target_quality,
                                skip_zones=skip_zones,now=now_t) if not route_rejection(f,water_mask,axis,side)]
                        targets = summit_targets(pool,water_mask,approach_shore)
                        pond_preview.patrol_frame(frame,follow_plan,water_mask,seen,pool,approach_shore,
                            "沿线找鱼 · 停车复核" if targets else "沿线找鱼 · 无合格目标")
                        personal.trace("沿线扫描：" + ("；".join(
                            f"{f.dist_to_player:.0f}px {pond_decision(f,water_mask,pool,approach_shore)[1]}"
                            for f in seen[:10]) or "未识别鱼影"),periodic=not targets)
                        if targets:
                            patrol.stop_walk(adapter)
                            mark_station.arrive(now_t,personal.number("settle",.4,.1,2),bank_right)
                            mark_station.side = 1 if targets[0].cx>axis else -1
                            previous = None
                            runtime.log(f"沿线见鱼，停车复核{'右' if mark_station.side>0 else '左'}岸。",detail=True)
                            continue
                    else:
                        pond_preview.patrol_frame(frame,follow_plan,water_mask,[],[],False,
                            "未扫描 · "+("仅巡逻" if test_mode else "等待＋定点" if station_marks else "等待路线稳定"))
                    pre_failure,previous = previous,frame
                    patrol.start_walk(adapter)
                    adapter.wait(.12,restore=False)
                    patrol.walk_seconds += .12
                    continue
                if not mark_station.side or now_t < mark_station.ready:
                    runtime.sleep(.10)
                    continue
            if summit_view is not None and not marked:
                if params.get("failure_images", True):
                    recovery_frames.append((frame, summit_view))
                    recovery_frames = recovery_frames[-4:]
                if recenter is not None:
                    pond_preview.patrol_frame(frame,summit_view,water_mask,[],[],approach_shore,"回中",marker)
                    patrol.stop_walk(adapter)
                    if return_frame is not None:
                        sx, sy = _measure_ground_shift_px(return_frame, frame)
                        skip_zones = shift_skip_zones(skip_zones,shift_dx=sx,shift_dy=sy,now=now_t)
                        return_frame = None
                    step, amount = recenter.observe(summit_view, now_t, guard.confirm)
                    heading = lane_heading(summit_view) if summit_view.found else 0.
                    personal.trace(f"回中 {step}：偏移 {summit_view.dist_to_line_px:.0f}px 航向 {heading:+.1f}° "
                                   f"修正 {recenter.moves}/12 稳定 {recenter.stable}/{guard.confirm}")
                    if step == "stop":
                        counters.stop_reason = "回中超时或双线方向未恢复"
                        if _restart_navigation(counters.stop_reason):
                            continue
                        runtime.log("直线折返：" + counters.stop_reason + "，保护停止。")
                        personal.capture_failure(recovery_frames, counters.stop_reason)
                        return InlandLakeFishingResult(False, counters.catches, counters.casts,
                                                       counters.eats, patrol.grid_steps, "line_lost")
                    if step not in ("ready","marker"):
                        if step == "yaw":
                            patrol._cam(runtime.controller, int(amount), 0)
                        elif step != "wait":
                            return_frame = frame.copy()
                            _hold_keys_pulse(adapter, (step,), amount)
                        runtime.sleep(.10)
                        continue
                    recenter = None
                    if shore_done and step!="ready":
                        counters.stop_reason = "靠岸后遇到终点，未确认回中"
                        personal.capture_failure(recovery_frames,counters.stop_reason)
                        return InlandLakeFishingResult(False,0,0,0,patrol.grid_steps,"return_failed")
                    if shore_done:
                        counters.stop_reason = "单次靠岸回中测试结束"
                        break
                    patrol.last_bearing_deg = 0
                    if review.side:
                        review.resume(now_t, personal.number("settle", .4, .1, 2))
                    else:
                        skip_fish_until = max(skip_fish_until, now_t + 1.5)
                if right_only and summit_view.found and not summit_view.at_dead_end and not turning:
                    tolerance = 6. if marker is not None else 8.
                    if summit_view.dist_to_line_px > personal.number("center_px",32,15,55) or abs(lane_heading(summit_view)) > tolerance:
                        patrol.stop_walk(adapter)
                        if right_steer_since is None:
                            right_steer_since = float(now_t)
                        if now_t-right_steer_since > 5.:
                            counters.stop_reason = "右线折返：车道对齐超时"
                            personal.capture_failure(recovery_frames,counters.stop_reason)
                            return InlandLakeFishingResult(False,counters.catches,counters.casts,counters.eats,
                                                           patrol.grid_steps,"line_lost")
                        step, amount = Recenter(now_t+5.,"",tolerance,personal.number("center_px",32,15,55)).observe(
                            summit_view,now_t,guard.confirm)
                        if step == "yaw":
                            patrol._cam(runtime.controller,int(amount),0)
                        elif step in ("left","right"):
                            _hold_keys_pulse(adapter,(step,),amount)
                        runtime.sleep(.06)
                        continue
                    right_steer_since = None
                if summit_view.at_dead_end or marker is not None:
                    review.side = 0
                if review.side and now_t > review.deadline:
                    personal.trace("鱼塘复查超时，恢复路线追踪")
                    review.finish(now_t)
                personal.trace(
                    f"双线={summit_view.found} 中心={summit_view.seed_xy[0]:.0f} "
                    f"偏移={summit_view.dist_to_line_px:.0f}px 方向={summit_view.bearing_deg:+.1f}° "
                    f"双T={summit_view.at_dead_end} 横线相对距离={marker} 确认={guard.marker_frames}/{guard.confirm}",
                    periodic=True,
                )
            if fixed and summit_view is not None:
                # Process the station in the normal event loop so timers, food and cancel stay active.
                if stations.side and (summit_view.at_dead_end or stations.advance(scans_per_side)):
                    corner_turn = ring and bool(personal.options().get("_diagonal"))
                    stations.side = 0
                    personal.options()["_diagonal"] = False
                    patrol.stop_walk(adapter)
                    _hold_keys_pulse(adapter,("forward",),tap)
                    runtime.sleep(personal.number("settle",.4,.1,2))
                    if corner_turn and (not summit_view.found or summit_view.dist_to_line_px>90):
                        counters.stop_reason = "环岛转向前单线未确认"
                        personal.capture_failure(recovery_frames,counters.stop_reason)
                        return InlandLakeFishingResult(False,counters.catches,counters.casts,counters.eats,patrol.grid_steps,"line_lost")
                    if corner_turn and not runtime.stopped:
                        from maapetit.agent.navigation.line_route import drag_yaw,YAW_PX_PER_DEG
                        if test_mode:
                            test_turns += 1
                        runtime.log("环岛 B 站结束，向右转 90° 并确认出口单线。")
                        drag_yaw(runtime,adapter,round(90*YAW_PX_PER_DEG),camera_move_fn=patrol._cam)
                        runtime.sleep(.3)
                    previous = None
                    guard.still = None
                    recenter = Recenter(task_time.monotonic()+5., "",personal.number("heading",8,3,18),
                                        personal.number("center_px",32,15,55))
                    skip_zones.clear()
                    personal.trace("短按 W 归正，停车复核引导线和终点")
                    continue
                if stations.side and now_t < skip_fish_until:
                    runtime.sleep(.1)
                    continue
                if stations.side and (not summit_view.found or summit_view.dist_to_line_px > 90):
                    if ring and stations.stage=="B":
                        counters.stop_reason = "环岛转角定位丢失，取消右转"
                        runtime.log(counters.stop_reason)
                        personal.capture_failure(recovery_frames,counters.stop_reason)
                        return InlandLakeFishingResult(False,counters.catches,counters.casts,counters.eats,patrol.grid_steps,"line_lost")
                    stations.empty = scans_per_side
                    stations.side = 1
                    continue
            can_scan_fish = (test_mode in (None,"shore") and phase=="road" and now_t>=exit_walk_until
                             and now_t >=  max(skip_fish_until, review.blocked_until)) and (
                summit_view is None or (summit_view.found and not summit_view.at_dead_end
                    and marker is None and guard.gap is None and guard.marker_frames == 0
                    and not turning and summit_view.dist_to_line_px <= 55 and abs(lane_heading(summit_view))<=12)
            )
            if right_only:
                can_scan_fish = can_scan_fish and right_lane.following_right and water_mask is not None
            if fixed:
                can_scan_fish = bool(stations.side and not test_mode)
            reviewing = bool(review.side and can_scan_fish)
            if reviewing and now_t < review.ready:
                runtime.sleep(.08)
                continue
            if marked:
                can_scan_fish = bool(mark_station.side and mark_station.ready<=now_t and not test_mode)
            detected = _detect_fish_with_water(frame, water_mask=water_mask) if can_scan_fish else []
            if marked:
                mark_station.scans += 1
            castable = filter_castable_inland_fishes(
                detected, target_quality=target_quality, skip_zones=skip_zones, now=now_t,
            ) if detected else []
            plan = summit_view if summit_view is not None else _plan_frame(frame, seg_res=seg_res)
            if marked:
                personal.options().update(_route_axis=center_plan.seed_xy[0],_route_side=mark_station.side)
                castable = [f for f in castable if not route_rejection(f,water_mask,center_plan.seed_xy[0],mark_station.side)]
            if marked and recast_target is not None and not recast_done:
                matched = match_fish_shadow(castable,(recast_target.cx,recast_target.cy),
                                            max_distance=85.,is_gold=recast_target.is_gold)
                if matched is not None and center_plan.reach_px>170:
                    _hold_keys_pulse(adapter,("forward" if matched.cy<450 else "backward",),.13)
                    runtime.log("确认超距：沿原线短移一次，复核同一鱼影后补抛。",detail=True)
                    mark_station.ready,mark_station.scans = now_t+.45,0
                    mark_station.nudge = recast_done = True
                    recast_target = matched
                    continue
                if mark_station.scans>=scans_per_side:
                    recast_target = None
                else:
                    runtime.sleep(.15)
                    continue
            if marked and recast_target is not None and recast_done:
                matched = match_fish_shadow(castable,(recast_target.cx,recast_target.cy),
                                            max_distance=90.,is_gold=recast_target.is_gold)
                castable = [matched] if matched is not None else []
            if right_only:
                castable = [fish for fish in castable if on_right_bank(fish.cx, plan.seed_xy[0])]
            if fixed and stations.side:
                castable = [fish for fish in castable if (fish.cx-640)*stations.side>20]
            if personal.enabled():
                pool = [f for f in castable if review.eligible(f)] if reviewing else castable
                phase_name = {"warn":"终点预判","walk":"步行接近终点","end":"终点确认"}.get(phase,
                    "返程确认" if guard.locked else "对侧复查" if reviewing else "巡逻" if can_scan_fish else "导航中 · 暂停找鱼")
                if marked:
                    phase_name = (f"＋ 第 {mark_station.count} 站" if station_marks else "沿线停车") + (
                        f" · {'右' if mark_station.side>0 else '左'}岸第 {mark_station.scans} 帧")
                    if water_mask is None:
                        phase_name += " · 无有效水面"
                    elif not castable:
                        phase_name += " · 无有效鱼影"
                if fixed:
                    mid = row_center(water_mask)
                    phase_name = f"{stations.stage} 站 " + ({-1:"左侧",1:"右侧"}.get(stations.side,phase_name))
                    if mid is not None:
                        phase_name += f" · 排中心 {mid:.0f}/450"
                pond_preview.patrol_frame(frame,plan,water_mask,detected,pool,approach_shore,phase_name,marker)
            if detected and summit:
                distances = ", ".join(f"{'左' if f.cx < 640 else '右'}{f.dist_to_player:.0f} "
                    + pond_decision(f,water_mask,castable,approach_shore)[1] for f in detected[:10])
                limit = personal.number("candidate", 560)
                rejected = sum(f.dist_to_player > limit for f in detected)
                personal.trace(f"鱼影 {len(detected)} 个，距离 px [{distances}]，超过 {limit:.0f}px 的有 {rejected} 个，筛选通过 {len(castable)} 个",
                               periodic=not (reviewing or castable))
            if reviewing:
                castable = [f for f in castable if review.eligible(f)]
                review.remaining -= 1
                personal.trace(f"{'左' if review.side < 0 else '右'}侧复查：候选 {len(castable)}，剩余 {review.remaining} 次")
                if not castable and review.remaining > 0:
                    runtime.sleep(.30)
                    continue
                if not castable:
                    review.finish(now_t)
            elif review.side and guard.gap is None and marker is None and summit_view and summit_view.found:
                runtime.sleep(.08)
                continue

            approaching_fish = False
            if castable and not (summit and (guard.gap is not None or guard.marker_frames)):
                if summit:
                    ready_fishes = summit_targets(castable, water_mask, approach_shore)
                    if reviewing and not ready_fishes:
                        if review.remaining <= 0:
                            review.finish(now_t)
                        runtime.sleep(.20)
                        continue
                else:
                    ready_fishes = [f for f in castable if is_ready_to_cast_inland(f, water_mask=water_mask)]
                if marked and mark_station.scans < min(3,scans_per_side):
                    runtime.sleep(.16)
                    continue
                if ready_fishes:
                    best_fish = ready_fishes[0]
                    patrol.stop_walk(adapter)
                    patrol.sync_sprint(runtime, adapter, frame, now_t, want=False)
                    if fixed and stations.facing != stations.side:
                        keys = facing_keys(combo,stations.side)
                        personal.trace(f"{stations.stage} 站转向 {keys} {tap*1000:.0f}ms")
                        _hold_keys_pulse(adapter, keys, tap)
                        stations.facing = stations.side
                        runtime.sleep(.16)
                        continue  # Detect again after the small displacement.
                    confirmed = _confirm_inland_fish(
                        runtime,
                        best_fish,
                        detect_fish,
                        target_quality=target_quality,
                        skip_zones=skip_zones,
                    )
                    if runtime.stopped:
                        counters.stop_reason = "手动停止"
                        return InlandLakeFishingResult(
                            False, counters.catches, counters.casts, counters.eats, patrol.grid_steps, "stopped"
                        )
                    if marked:
                        rejection = "二次未识别同一鱼影"
                        if confirmed is not None:
                            new_seg = _segment_frame(confirmed[1])
                            new_water = new_seg.water_mask if new_seg is not None and new_seg.water_px>=2000 else None
                            check_axis,check_lane,_ = _marked_view(confirmed[1],new_seg)
                            if not check_axis.found:
                                recovered = approach.reacquire(route_mask(confirmed[1]),route_lines,bank_right)
                                if recovered is not None:
                                    check_axis,check_lane = recovered
                            if (not check_lane.found or check_lane.dist_to_line_px>max_center
                                    or abs(lane_heading(check_lane))>max_heading):
                                rejection = "白线或朝向未稳定"
                            else:
                                personal.options()["_route_axis"] = check_axis.seed_xy[0]
                                state,reason = pond_decision(confirmed[0],new_water,[confirmed[0]],approach_shore)
                                rejection = reason if state=="skip" else ""
                        if rejection:
                            text = f"选中后复核失败 · {best_fish.dist_to_player:.0f}px · {rejection}"
                            personal.trace(text)
                            personal.options()["_preview_next"] = 0
                            pond_preview.patrol_frame(frame,plan,water_mask,detected,castable,approach_shore,text)
                            skip_zones.append((best_fish.cx,best_fish.cy,task_time.monotonic()+1.0))
                            runtime.sleep(.15)
                            continue
                    if fixed and (confirmed is None or (confirmed[0].cx-640)*stations.side<=20):
                        stations.empty += 1
                        runtime.sleep(.15)
                        continue
                    if summit and (confirmed is None or (reviewing and not review.eligible(confirmed[0]))
                            or (right_only and not on_right_bank(confirmed[0].cx, plan.seed_xy[0]))):
                        personal.trace(f"二次确认失败，暂时跳过 x={best_fish.cx:.0f}")
                        review.missed(best_fish, task_time.monotonic(), int(personal.number("scans",3,1,6)))
                        runtime.sleep(.15)
                        continue
                    if confirmed is not None and test_mode == "shore":
                        settled = _segment_water_only(confirmed[1])
                        wm = settled.water_mask if settled is not None and settled.water_px >= 2000 else None
                        if not safe_bank(confirmed[0],wm,personal.number("bank_margin",30,10,90)):
                            review.missed(best_fish,now_t,2)
                            continue
                        result = _approach_shore_airwall(runtime,adapter,confirmed[0],confirmed[1],
                            detect_fish=detect_fish,plan_line_fn=_plan_frame,target_quality=target_quality,
                            skip_zones=skip_zones,water_mask=wm,segment_frame=_segment_water_only)
                        key = next((_OPPOSITE_MOVE_KEY[k] for k in result.keys if k in ("left","right")),"")
                        if not result.keys:
                            review.missed(best_fish,task_time.monotonic(),2)
                            continue
                        if abs(result.cum_dx)<5:
                            counters.stop_reason = "未检测到横向位移，请在两侧有水且仍有靠岸空间的位置重试"
                            runtime.log(counters.stop_reason)
                            personal.capture_failure(recovery_frames,counters.stop_reason)
                            return InlandLakeFishingResult(False,0,0,0,patrol.grid_steps,"shore_unverified")
                        personal.trace(f"单次靠岸测试，横向移动 {result.cum_dx:.0f}px，开始回中")
                        shore_done = True
                        recenter = Recenter(task_time.monotonic()+5.,key,
                            personal.number("heading",8,3,18),personal.number("center_px",32,15,55))
                        continue
                    if confirmed is not None and not test_mode and tracker is not None:
                        caught_before = counters.catches
                        personal.trace(f"确认目标 x={best_fish.cx:.0f}，距离 {best_fish.dist_to_player:.0f}px")
                        if marked:
                            personal.options()["_last_cast_cancel"] = ""
                            previous_shot_side = mark_station.side
                            recover_yaw = 0
                            viewport = runtime.frame_viewport
                            capture_size = viewport.frame_size if viewport is not None else (frame.shape[1],frame.shape[0])
                            profile = (str(params.get("line_count")),capture_size[0],capture_size[1])
                            adaptive_tracker = marked_calibration.setdefault(profile,CoastalAdaptiveTracker())
                        school_status, new_skip_until = _run_confirmed_school_session(
                            runtime,
                            adapter,
                            patrol,
                            initial_target=confirmed[0],
                            initial_frame=confirmed[1],
                            water_mask=water_mask,
                            approach_shore=approach_shore,
                            segment_frame=_segment_water_only,
                            plan_frame=_plan_frame,
                            detect_fish=detect_fish,
                            detect_fish_with_water=lambda img, wm: _detect_fish_with_water(
                                img, water_mask=wm, for_escape=True
                            ),
                            c_vision=c_vision,
                            f_vision=f_vision,
                            detector=detector,
                            fd_vision=fd_vision,
                            adaptive_tracker=adaptive_tracker,
                            stop_ctrl=stop_ctrl,
                            net_guard=net_guard,
                            tracker=tracker,
                            harvest_counts=harvest_counts,
                            counters=counters,
                            skip_zones=skip_zones,
                            target_quality=target_quality,
                            verify_fish_before_release=bool(params.get("verify",True)),
                            direct_first_move=cast_strategy.direct_first_move,
                            predictive_lead=cast_strategy.predictive_lead,
                            bite_timeout=bite_timeout,
                            reel_timeout=reel_timeout,
                            auto_eat=auto_eat,
                            record_harvest=record_harvest,
                            footprints_vision=footprints_vision,
                            footprints_state=footprints_state,
                        )
                        if marked:
                            mark_station.attempts += 1
                            mark_station.scans = 0
                            origin = task_time.monotonic()
                            marked_align = _realign(origin,personal.options().get("_return_key",""))
                            cancel = personal.options().get("_last_cast_cancel")
                            if cancel=="out_of_range" and not recast_done:
                                recast_target = confirmed[0]
                                skip_zones[:] = [zone for zone in skip_zones if
                                    math.hypot(zone[0]-best_fish.cx,zone[1]-best_fish.cy)>85]
                            elif recast_done or mark_station.attempts >= 2:
                                recast_target, recast_done = None, False
                                mark_station.next_side(origin,bank_right or not station_marks)
                            if cancel:
                                failure_cap = runtime.capture()
                                cast_evidence = (frame,confirmed[1],
                                    failure_cap if failure_cap is not None else frame,plan,cancel)
                            personal.trace("定点抛竿动作结束，先恢复朝向和白线，再检查鱼塘。")
                        elif fixed:
                            stations.attempts += 1
                            stations.failures = stations.failures+1 if counters.catches==caught_before else 0
                            stations.empty = 0
                            previous = None
                            guard.still = None
                            skip_fish_until = max(new_skip_until,task_time.monotonic()+personal.number("settle",.4,.1,2))
                            key = personal.options().get("_return_key","")
                            if key:
                                recenter = Recenter(task_time.monotonic()+5.,key,
                                    personal.number("heading",8,3,18),personal.number("center_px",32,15,55))
                                stations.facing = 0
                            personal.trace(f"{stations.stage} 站本侧第 {stations.attempts} 次，保留朝向复查")
                        elif summit:
                            previous = None
                            guard.still = guard.gap = None
                            guard.streak = 0
                            now = task_time.monotonic()
                            recenter = Recenter(now + 5., personal.options().get("_return_key", ""),
                                personal.number("heading",8,3,18),personal.number("center_px",32,15,55))
                            scans = int(personal.number("scans", 3, 1, 6))
                            if right_only:
                                review.finish(now)
                                right_lane.reset()
                            elif school_status == "continue":
                                if counters.catches == caught_before:
                                    review.missed(best_fish, now, scans)
                                    personal.trace(f"本次未钓获，跳过原目标，剩余复查 {review.remaining} 次")
                                elif reviewing and not review.retrying:
                                    review.finish(now)
                                elif params.get("review_bank", True):
                                    review.start(best_fish.cx, now, personal.number("settle", .4, .1, 2), scans)
                                    personal.trace("回中后复查" + ("左侧" if review.side < 0 else "右侧"))
                                else:
                                    review.finish(now)
                            if review.side:
                                new_skip_until = 0.
                        if new_skip_until > skip_fish_until:
                            skip_fish_until = new_skip_until
                        if school_status == "stop":
                            break
                        if school_status in ("stopped", "network_disconnected", "rod_equip_failed"):
                            return InlandLakeFishingResult(
                                False,
                                counters.catches,
                                counters.casts,
                                counters.eats,
                                patrol.grid_steps,
                                school_status,
                            )
                        continue
                else:
                    approaching_fish = True

            if marked:
                if mark_station.scans >= scans_per_side:
                    if castable and not mark_station.nudge and center_plan.reach_px>160:
                        mark_station.nudge = True
                        target = castable[0]
                        _hold_keys_pulse(adapter,("forward" if target.cy<450 else "backward",),.13)
                        mark_station.ready = task_time.monotonic()+.4
                        mark_station.scans = 0
                        personal.trace("本岸鱼影距离不足，沿线短移一次复核。")
                    else:
                        personal.trace("本岸检查结束：" + ("鱼影不可达" if castable else "无有效鱼影"))
                        mark_station.next_side(now_t,bank_right or not station_marks)
                        recast_target, recast_done = None, False
                        if not mark_station.side:
                            marked_align = _realign(now_t)
                runtime.sleep(.16)
                continue

            if fixed and stations.side:
                stations.empty += 1
                runtime.sleep(.17)
                continue

            if summit:
                motion = (math.hypot(*_measure_ground_shift_px(previous,frame))
                          if previous is not None and patrol.walking else 0.)
                forward = 0.
                if fixed and previous is not None and patrol.walking and (motion<2 or not plan.found):
                    forward = forward_progress(previous,frame)
                    motion = max(forward,motion)
                previous = frame.copy()
                action = guard.observe(plan, now_t, patrol.walking, motion, forward)
                if budget.observe(action=="track" and patrol.walking, motion):
                    runtime.log("重启巡逻成功，已确认路线和连续位移。")
                if test_mode=="endpoint" and return_started is not None:
                    if not guard.locked and action=="track":
                        counters.stop_reason = "终点测试已确认转身并沿反向道路返回"
                        runtime.log(counters.stop_reason)
                        break
                    if now_t-return_started>10:
                        counters.stop_reason = "掉头后未能确认返程位移"
                        personal.capture_failure(recovery_frames,counters.stop_reason)
                        return InlandLakeFishingResult(False,0,0,0,patrol.grid_steps,"return_failed")
                if action != "track":
                    gap_time = 0 if guard.gap is None else now_t - guard.gap
                    personal.trace(f"导航 {action} 断线 {gap_time:.2f}s 延长 {guard.extension:.1f}s 前进 {forward:.1f}px 位移 {motion:.1f}px 纠偏 {guard.attempts} "
                                   f"终点确认 {guard.marker_frames}/{guard.confirm}")
                elif turning:
                    if test_mode=="endpoint":
                        return_started = now_t
                    turning = False
                    runtime.log("直线折返：掉头后已重新确认双线。")
                if action == "track" and review.side and marker is None:
                    patrol.stop_walk(adapter)
                    runtime.sleep(.06)
                    continue
                if action != "track":
                    patrol.sync_sprint(runtime,adapter,frame,now_t,want=False)
                    if action == "straight" and ring and stations.stage=="B":
                        # Never continue blindly through a junction onto the forbidden branch.
                        patrol.stop_walk(adapter)
                        runtime.sleep(.07)
                        continue
                    if action == "straight" and not turning and not review.side:
                        patrol.start_walk(adapter)
                        adapter.wait(PATROL_TICK_S,restore=False)
                        patrol.walk_seconds += PATROL_TICK_S
                        continue
                    patrol.stop_walk(adapter)
                    if action == "stop":
                        counters.stop_reason = "掉头后未找回双线" if turning else guard.stop_reason
                        if _restart_navigation(counters.stop_reason,manual_only=turning):
                            continue
                        runtime.log(f"{patrol_name}：{counters.stop_reason}，保护停止。")
                        personal.capture_failure(recovery_frames, counters.stop_reason)
                        return InlandLakeFishingResult(False, counters.catches, counters.casts,
                                                       counters.eats, patrol.grid_steps, "line_lost")
                    if action == "turn":
                        if test_mode=="roundtrip" and test_turns>=1:
                            counters.stop_reason = "往返测试已到达另一端"
                            break
                        if not test_mode and route_end_mode == "stop":
                            counters.stop_reason = "已到达双排 T 形终点"
                            break
                        runtime.log("双排 T 形终点已确认，执行掉头。")
                        stations = Stations(ring)
                        turning = True
                        skip_zones.clear()
                        previous = None
                        guard.still = None
                        if not reverse_lock(runtime,adapter,patrol._cam,_plan_frame,pitch_to_top_down,
                                personal.trace,recovery_frames,int(personal.number("lock_frames",4,2,8)),
                                min(4.,personal.number("heading",8,3,18)) if right_only else personal.number("heading",8,3,18),
                                int(personal.number("turn_retry",2,0,3)), max_offset=48 if right_only else 85):
                            counters.stop_reason = "掉头后未找回双线"
                            runtime.log(counters.stop_reason)
                            if not runtime.stopped:
                                personal.capture_failure(recovery_frames,counters.stop_reason)
                            return InlandLakeFishingResult(False, counters.catches, counters.casts,
                                                           counters.eats, patrol.grid_steps, "turn_failed")
                        approach_end.seen = approach_end.distance = None
                        test_turns += 1
                        guard.gap = task_time.monotonic()
                        exit_walk_until = guard.gap + 1.2
                        patrol.last_bearing_deg = 0
                    elif action == "correct":
                        if right_only and guard.gap is not None:
                            patrol.stop_walk(adapter)
                            counters.stop_reason = "右线折返：断线且无位移，不在梯段横移"
                            personal.capture_failure(recovery_frames,counters.stop_reason)
                            return InlandLakeFishingResult(False,counters.catches,counters.casts,
                                                           counters.eats,patrol.grid_steps,"line_lost")
                        key = "left" if guard.attempts % 2 else "right"
                        _hold_keys_pulse(adapter,(key,),.10)
                    runtime.sleep(.06)
                    continue
                if fixed:
                    corner = observation.get("corner")
                    junction = ring and stations.stage=="B"
                    if junction:
                        if junction_start is None:
                            junction_start = now_t
                    else:
                        junction_start = None
                    missed = junction_start is not None and (now_t-junction_start>6 or stations.travel>630)
                    if ring and ((junction and (missed or (corner is not None and corner < -35)))
                                 or (not junction and corner is not None and corner < 75)):
                        patrol.stop_walk(adapter)
                        counters.stop_reason = "环岛路口与站位不符，保护停止"
                        runtime.log(counters.stop_reason)
                        personal.capture_failure(recovery_frames,counters.stop_reason)
                        return InlandLakeFishingResult(False,counters.catches,counters.casts,counters.eats,patrol.grid_steps,"line_lost")
                    if plan.dist_to_line_px>personal.number("center_px",32,15,55) or abs(lane_heading(plan))>personal.number("heading",8,3,18):
                        patrol.stop_walk(adapter)
                        patrol.sync_sprint(runtime,adapter,frame,now_t,want=False)
                        recenter = Recenter(now_t+5.,"",personal.number("heading",8,3,18),personal.number("center_px",32,15,55))
                        continue
                    arrived = (not test_mode or ring) and stations.arrived(water_mask,corner,motion,guard.confirm)
                    if not test_mode and not ring:
                        personal.trace(f"下一站 {stations.stage} {stations.reason} 排中心={stations.previous_center} "
                                       f"位移={stations.travel:.0f}px 隔断={stations.absent}",periodic=not arrived)
                    if arrived:
                        patrol.stop_walk(adapter)
                        patrol.sync_sprint(runtime,adapter,frame,now_t,want=False)
                        if test_mode and ring and test_turns >= 4 and stations.stage == "A":
                            runtime.log("仅巡逻完成：四次右转后通过末段并重新到达起始侧 A 站。")
                            return InlandLakeFishingResult(True, 0, 0, 0, patrol.grid_steps, "ring_completed")
                        stations.begin()
                        if test_mode:
                            stations.side = 1
                            stations.empty = scans_per_side
                        personal.options()["_diagonal"] = junction
                        skip_zones.clear()
                        previous = None
                        guard.still = None
                        skip_fish_until = 0.
                        runtime.log(f"{patrol_name} {stations.stage} 站停车，" + ("仅巡逻" if test_mode else "左前方斜钓，最多两次" if junction else "先查左侧，再查右侧"))
                        runtime.sleep(personal.number("station_wait",1,.3,4))
                        continue
                    if junction and not stations.corner_votes and plan.reach_px < 28:
                        patrol.stop_walk(adapter)
                        runtime.sleep(.08)
                        continue
                    if junction and stations.corner_votes:
                        patrol.stop_walk(adapter)
                        runtime.sleep(.065)
                        continue
                    patrol.sync_sprint(runtime,adapter,frame,now_t,want=bool(enable_sprint and not guard.locked
                        and not ring and stations.stage!="B" and phase=="road" and water_mask is None and now_t>=exit_walk_until))
                    patrol.start_walk(adapter)
                    adapter.wait(PATROL_TICK_S,restore=False)
                    patrol.walk_seconds += PATROL_TICK_S
                    continue
            if debug_hud.is_active():
                debug_hud.update_fishing(
                    mode="inland_lake",
                    phase="patrolling",
                    phase_label="鱼塘 2D 沿线巡逻",
                    detail=(
                        f"bearing={plan.bearing_deg:+.1f}° preview={plan.preview_bearing_deg:+.1f}° "
                        f"reach={int(plan.reach_px)}px {'RUN' if patrol.currently_sprinting else 'WALK'}"
                    ),
                    cast_no=counters.casts,
                    catches=counters.catches,
                )

            step_status, fwd_px = patrol.step(
                runtime,
                adapter,
                frame,
                plan,
                now=now_t,
                align_camera=align_camera,
                loop_at_end=(route_end_mode == "turnaround"),
                has_fish_candidate=approaching_fish or bool(castable),
                enable_sprint=enable_sprint and phase in ("road","warn") and now_t>=exit_walk_until and not guard.locked,
            )
            if step_status == "moved":
                skip_zones = shift_skip_zones(skip_zones, shift_dy=fwd_px, now=task_time.monotonic())
            elif step_status == "turned_around":
                skip_zones.clear()
                skip_fish_until = 0.0
            elif step_status == "corner_needs_camera":
                counters.stop_reason = "需要自动转镜头"
                runtime.log("白线在此转弯或到达终点，但未开启自动转镜头，鱼塘自动钓鱼停止。")
                return InlandLakeFishingResult(
                    False, counters.catches, counters.casts, counters.eats, patrol.grid_steps, "corner_needs_camera"
                )
            elif step_status == "line_lost":
                counters.stop_reason = "丢失白线"
                runtime.log(
                    f"看不到脚下的白线，鱼塘自动钓鱼停止（共钓获 {counters.catches} 条）。"
                    "请检查白线是否连续、有没有被物件挡住。"
                )
                return InlandLakeFishingResult(
                    False, counters.catches, counters.casts, counters.eats, patrol.grid_steps, "line_lost"
                )
            elif step_status == "route_end":
                counters.stop_reason = "到达路线终点"
                break

        if runtime.stopped:
            counters.stop_reason = "手动停止"
            return InlandLakeFishingResult(
                False, counters.catches, counters.casts, counters.eats, patrol.grid_steps, "stopped"
            )
        return InlandLakeFishingResult(
            True,
            counters.catches,
            counters.casts,
            counters.eats,
            patrol.grid_steps,
            counters.stop_reason or "completed",
        )
    except NavigationError as exc:
        if runtime.stopped:
            counters.stop_reason = "手动停止"
            return InlandLakeFishingResult(
                False, counters.catches, counters.casts, counters.eats, patrol.grid_steps, "stopped"
            )
        runtime.log(f"鱼塘自动钓鱼因操作异常安全停止：{exc}")
        return InlandLakeFishingResult(
            False, counters.catches, counters.casts, counters.eats, patrol.grid_steps, "navigation_error"
        )
    finally:
        patrol.close(adapter)
        adapter.release()
        finish_status = (
            "stopped"
            if runtime.stopped or counters.stop_reason in ("手动停止", "丢失白线")
            else "completed"
        )
        if tracker is not None:
            tracker.finish(
                status=finish_status,
                stop_reason=counters.stop_reason,
                casts=counters.casts,
                catches=counters.catches,
                gold_catches=counters.gold_catches,
                eats=counters.eats,
                timeouts=counters.timeouts,
                fish=harvest_counts,
            )
        if runtime.stopped:
            runtime.log(_summary("已停止"), after_stop=True)
        else:
            runtime.log(_summary("已完成"))


def _active_personal_route(params) -> bool:
    if not params.get("summit") or params.get("right_lane"):
        return False
    if params.get("ring"):
        return bool(not params.get("marked_route") and params.get("mode", "fishing_ring") == "fishing_ring")
    return bool(params.get("marked_route") and params.get("mode", "fishing_summit") == "fishing_summit")


@agent_action("maapetit.personal_route")
class PersonalRouteAction(CustomAction):
    """CustomAction entry for white-line inland-lake patrol auto-fishing."""

    @personal.personal_run
    def run(self, context, argv) -> bool:
        params = parse_custom_param(argv.custom_action_param)
        if not _active_personal_route(params) or params.get("test_mode"):
            personal.trace("个人路线配置不完整；请重新选择直线折返或环岛。")
            return False
        runtime = Runtime(context)
        adapter = runtime._foreground_input()
        if is_pond_route(params):
            # Call the same action loop as the native pond; do not run a
            # second personal_run decorator (or create a second session).
            from maapetit.agent.action import inland_lake_fishing as pond
            # The session wrapper has already validated the run ID. Never
            # re-apply a caller-supplied private field over that identity.
            settings = pond_options(personal.options() if personal.enabled() else params)
            if personal.enabled():
                personal.options().update(settings)
            result = pond.run_inland_lake_fishing(
                runtime, adapter, settings, context=context,
                maa_task_id=getattr(getattr(argv, "task_detail", None), "task_id", None),
            )
            return bool(result.succeeded)
        result = run_inland_lake_fishing(runtime, adapter, params, context=context)
        return bool(result.succeeded)


@agent_action("maapetit.pond_preview")
class PondPreviewAction(CustomAction):
    def run(self, context, argv) -> bool:
        return pond_preview.inspect_loop(Runtime(context, allow_background=True))


@agent_action("maapetit.summit_test")
class SummitTestAction(CustomAction):
    @personal.personal_run
    def run(self, context, argv) -> bool:
        options = personal.options()
        if is_pond_route(options) and _active_personal_route(options):
            options.update(pond_options(options))
            if options.get("test_mode") == "route":
                from maapetit.agent.test_and_logs_bridge import pond_route
                return pond_route(Runtime(context), options)
        if options.get("test_mode")=="inspect":
            return pond_preview.inspect_scheme(Runtime(context,allow_background=True),options)
        if options.get("test_mode") != "route":
            return False
        if not options.get("summit"):
            from maapetit.agent.test_and_logs_bridge import route_only
            return route_only(context,argv,options)
        if not _active_personal_route(options):
            return False
        runtime = Runtime(context)
        settings = dict(options, auto_eat=False, auto_claim_footprints=False, record_harvest=False,
                        max_catches=0,custom_stop=True,custom_target_catches=0,custom_max_duration_minutes=10,
                        no_catch_stop_minutes=0, route_end_mode="turnaround",approach_shore=False)
        result = run_inland_lake_fishing(runtime,runtime._foreground_input(),settings,context=context)
        return bool(result.succeeded)
