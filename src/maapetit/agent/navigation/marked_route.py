"""Linear pond signs: one transverse crossing is a station; two detached bars end the route."""
from __future__ import annotations

from dataclasses import dataclass
import math

import cv2
import numpy as np

from maapetit.agent.img_types import Frame
from maapetit.agent.navigation.line_contour import LineContour2DPlan


@dataclass(frozen=True)
class RouteSign:
    kind: str
    y: float


def route_mask(frame: Frame, segmented: Frame | None = None) -> Frame:
    """Normalize both 16:9 and 16:10 to the planner coordinate system."""
    img = cv2.resize(frame[:, :, :3], (1280, 720))
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    white = cv2.inRange(hsv, np.array([0,0,190],np.uint8), np.array([179,100,255],np.uint8))
    if segmented is not None and segmented.ndim == 2:
        white = cv2.bitwise_or(white, cv2.resize(segmented, (1280, 720), interpolation=cv2.INTER_NEAREST))
    white[:, :370] = 0
    white[:, 910:] = 0
    return white


def _pieces(mask, vertical, *, relaxed=False):
    shape = (3, 19 if relaxed else 45) if vertical else (51, 3)
    clean = cv2.morphologyEx(mask, cv2.MORPH_OPEN,
                             cv2.getStructuringElement(cv2.MORPH_RECT, shape))
    n, labels, stats, _ = cv2.connectedComponentsWithStats(clean)
    result = []
    for i in range(1, n):
        x, y, w, h, area = map(int, stats[i])
        if vertical and (h < 65 or w > h * .62) or not vertical and (w < 57 or h > 30):
            continue
        ys, xs = np.where(labels[y:y+h, x:x+w] == i)
        if area < 95:
            continue
        if vertical:
            if relaxed and area/h > 38:
                continue
            slope, offset = np.polyfit(ys+y, xs+x, 1)
            result.append((float(slope), float(offset), y, y+h))
        else:
            result.append((x, x+w, y+(h-1)*.5, w))
    return result


def marked_view(mask: Frame, lines: int = 2, right: bool = False, *, foot_occluded: bool = False) -> tuple[LineContour2DPlan,LineContour2DPlan,RouteSign | None]:
    """Return separate center/follow plans. Road crops never depend on the fish search band."""
    vertical = []
    # Shorter morphological kernel tolerates a slanted single rail after
    # descent. Keep the minimum component length, width and projection gate.
    for slope, offset, low, high in _pieces(mask, True, relaxed=lines==1):
        at_foot = slope * 450 + offset
        near_foot = low <= 451 and high >= 370
        if foot_occluded:
            near_foot = low <= 520 and high >= 235 and high-low >= 85
        if abs(at_foot-640) <= 185 and near_foot:
            if not any(abs(at_foot-v[0])<18 for v in vertical):
                vertical.append((at_foot, slope, offset, low, high))
    vertical.sort()
    if lines == 1:
        chosen = [min(vertical, key=lambda v: abs(v[0]-640))] if vertical else []
    else:
        pairs = [(a,b) for i,a in enumerate(vertical) for b in vertical[i+1:]
                 if 45 <= b[0]-a[0] <= 180 and abs(a[1]-b[1]) < .28
                 and min(a[4],b[4])-max(a[3],b[3]) >= 55]
        chosen = list(min(pairs,key=lambda pair: abs((pair[0][0]+pair[1][0])/2-640))) if pairs else []

    if not chosen:
        return LineContour2DPlan(False, False), LineContour2DPlan(False, False), None

    def make(lanes) -> LineContour2DPlan:
        reach = max(0, 450 - max(v[3] for v in lanes))
        def point(y):
            return (sum(v[1]*y+v[2] for v in lanes)/len(lanes),float(y))
        seed,tgt,preview = point(450), point(265), point(165)
        return LineContour2DPlan(True,False,math.degrees(math.atan2(tgt[0]-640,185)),
                math.degrees(math.atan2(preview[0]-640,285)), seed,tgt,preview,
                abs(seed[0]-640),float(reach),rear_px=max(0,min(v[4] for v in lanes)-450))
    center = make(chosen)
    target = make(chosen[-1:]) if right and lines==2 else center
    bars = []
    for left, end, y, width in _pieces(mask, False):
        xs = [lane[1]*y+lane[2] for lane in chosen]
        if 95 <= y <= 465 and width <= 310 and left-7 <= xs[0] <= xs[-1] <= end+7:
            crossing = all(lane[3]+12 < y < lane[4]-12 for lane in chosen)
            bars.append((y, crossing, left,end))
    signs = [RouteSign("station",y) for y,cross,_,_ in bars if cross]
    # The nearer bar must be separated from the *top* of the approaching runway;
    # two crossbars through the lanes, and a T sharing a boundary, are not endpoints.
    for y,cross,l,r in bars:
        if cross or not all(y+7 < lane[3] for lane in chosen):
            continue
        if any(not c and 15 <= y-other <= 150 and min(r,rr)-max(l,ll) >= 45
               for other,c,ll,rr in bars):
            signs.append(RouteSign("end",y))
    ambiguous = [RouteSign("unknown",y) for y,c,*_ in bars if not c]
    return center,target,max(signs or ambiguous,key=lambda sign:sign.y,default=None)


@dataclass
class StationApproach:
    """Remember a real crossing before the sprite breaks the rails at the feet.

    Screen space is 1280x720. Only an observed crossing can arm a station.
    A loose bar is useful for continuity, never for deciding to turn around.
    """
    axis: tuple[LineContour2DPlan, LineContour2DPlan] | None = None
    y: float = 0.
    first_y: float = 0.
    seen: float = 0.
    started: float = 0.
    hits: int = 0
    crossing: bool = False
    waiting: bool = False

    def finish(self) -> None:
        # Retain the last geometry only for matching visible rails while parked.
        self.hits = 0
        self.waiting = self.crossing = False

    def observe(self, mask: Frame, center: LineContour2DPlan, follow: LineContour2DPlan,
                sign: RouteSign | None, now: float, suppress: bool) -> RouteSign | None:
        self.waiting = False
        if sign is not None and sign.kind == "end":
            self.finish()
            self.axis = None
            return sign
        direct = sign is not None and sign.kind == "station" and center.found
        if not self.hits:
            if direct and sign is not None and (not suppress or sign.y <= 310):
                self.axis = center, follow
                self.first_y = self.y = sign.y
                self.started = self.seen = now
                self.hits, self.crossing = 1, True
                return sign
            if not suppress and center.found and center.reach_px >= 135:
                self.axis = center, follow
                self.seen = now
            if suppress and self.axis is not None and sign is None:
                # A briefly hidden rail must not re-arm this same station.
                x = self.axis[0].seed_xy[0]
                for left, end, row, width in _pieces(mask, False):
                    if 375 <= row <= 495 and 65 <= width <= 310 and left-15 <= x <= end+15:
                        return RouteSign("unknown", row)
            if suppress or self.axis is None or now - self.seen > .55 or center.found:
                return sign
        assert self.axis is not None
        axis = self.axis[0]
        dt = now - self.seen
        # Forward movement makes the *same* bar descend. Don't jump to the
        # next pond, an off-axis decoration, or a frame from before a pause.
        def plausible(y: float) -> bool:
            if not self.hits:
                return 350 <= y <= 485
            return (0 <= dt <= .70 and now-self.started <= 4.5
                    and self.y-13 <= y <= min(510, self.y+min(185, 40+500*dt)))

        # A low capture rate must not leave the track permanently stale. Only
        # re-lock to a fully visible *same* crossing, anchored to both the
        # tracked lane and previous bar, never to a detached bar or a new pond.
        relock = (
            direct and sign is not None and .70 < dt <= 2.2 and now-self.started <= 4.5
            and self.y-13 <= sign.y <= self.y+185
            and abs(center.seed_xy[0]-axis.seed_xy[0]) <= 32
            and abs(follow.seed_xy[0]-self.axis[1].seed_xy[0]) <= 32
            and abs(center.preview_xy[0]-axis.preview_xy[0]) <= 60
        )
        if direct and sign is not None and (plausible(sign.y) or relock):
            y = sign.y
            self.crossing = True
            self.started = now  # freshness is since the last clear +, not first sight
            self.axis = center, follow
        else:
            matches = []
            for left, end, row, width in _pieces(mask, False):
                x = axis.seed_xy[0]+(450-row)*(axis.preview_xy[0]-axis.seed_xy[0])/285
                if (plausible(row) and 65 <= width <= 310 and left-15 <= x <= end+15
                        and abs((left+end)/2-x) <= 82):
                    matches.append(row)
            if not matches or any(15 <= y-z <= 150 for y in matches for z in matches):
                if not self.hits:
                    return sign
                # No extrapolated stop or timed advance: wait in place for the
                # same band to reappear, using the normal sign review timeout.
                self.waiting = True
                return RouteSign("unknown", self.y)
            y = min(matches, key=lambda row: abs(row-self.y)) if self.hits else max(matches)
            if not self.hits:
                self.started, self.first_y = now, y
        self.y, self.seen = y, now
        self.hits += 1
        self.waiting = not self.crossing
        return RouteSign("station" if self.crossing else "unknown", y)

    def reacquire(self, mask: Frame, lines: int, right: bool) -> tuple[LineContour2DPlan,LineContour2DPlan] | None:
        """Use visible rail fragments, not a cached pose, to align after braking."""
        if self.axis is None:
            return None
        center, follow, _ = marked_view(mask, lines, right, foot_occluded=True)
        if (center.found and abs(center.seed_xy[0]-self.axis[0].seed_xy[0]) <= 32
                and abs(follow.seed_xy[0]-self.axis[1].seed_xy[0]) <= 32):
            return center, follow
        return None


@dataclass
class MarkedStation:
    side: int = 0
    ready: float = 0.
    scans: int = 0
    attempts: int = 0
    suppress: bool = False
    clear: int = 0
    count: int = 0
    nudge: bool = False

    def arrive(self, now, wait, right_only):
        self.side = 1 if right_only else -1
        self.ready, self.scans, self.attempts = now+wait, 0, 0
        self.suppress, self.clear, self.nudge = True, 0, False
        self.count += 1

    def next_side(self, now, right_only):
        self.side = 1 if self.side < 0 and not right_only else 0
        self.ready, self.scans, self.attempts, self.nudge = now+.4, 0, 0, False

    def observe_clear(self, sign: RouteSign | None):
        """Re-arm after the station clears the arrival band, not the entire frame."""
        if not self.suppress or self.side:
            return
        station_at_feet = sign is not None and sign.kind in ("station","unknown") and sign.y >= 375
        self.clear = 0 if station_at_feet else self.clear+1
        if self.clear >= 4:
            self.suppress = False


def in_fish_band(y, height=720):
    return .21*height <= y <= .73*height


def requested_sign(sign: RouteSign | None, stations: bool, ends: bool) -> RouteSign | None:
    """'None' disables *one* marker, not the other or navigation itself."""
    if sign is None:
        return None
    if sign.kind == "station":
        return sign if stations else None
    if sign.kind == "end":
        return sign if ends else None
    return sign if stations or ends else None


def stair_ahead(frame: Frame, x: float = 640) -> bool:
    """Parallel riser edges are negative endpoint evidence, never a turn cue."""
    # A narrow region ahead of the avatar, not the sprite or the side ponds.
    strip = frame[100:315, int(x)-48:int(x)+48, :3]
    if not strip.size:
        return False
    gray = cv2.cvtColor(strip, cv2.COLOR_BGR2GRAY)
    grad = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    peaks = np.where(np.maximum((grad>48).mean(axis=1), (grad< -48).mean(axis=1))>.48)[0]
    return bool(len(peaks) and np.count_nonzero(np.diff(peaks)>3) >= 4)


@dataclass
class NaturalEnd:
    """An observed shrinking runway with a visible rear rail, not a line outage."""
    armed: bool = False
    approaching: bool = False
    blocked: bool = False

    def observe(self, frame: Frame, mask: Frame, plan: LineContour2DPlan, *, gap: bool) -> RouteSign | None:
        if gap or not plan.found:
            self.armed = self.approaching = self.blocked = False
            return None
        if plan.reach_px >= 160:
            self.armed = True
            self.approaching = self.blocked = False
            return None
        if not self.armed or plan.dist_to_line_px > 48:
            return None
        x = plan.seed_xy[0]
        # The continuation above a break and the wooden steps themselves
        # invalidate this tip for its whole approach, including sprite occlusion.
        for slope, offset, top, bottom in _pieces(mask, True):
            if bottom < 450-plan.reach_px-6 and abs((slope*450+offset)-x) < 50:
                self.blocked = True
        if stair_ahead(frame, x):
            self.blocked = True
        if self.blocked:
            return None
        if plan.reach_px > 55:
            self.approaching = True
            return None
        if not self.approaching or plan.rear_px < 115:
            return None
        return RouteSign("end", 450-plan.reach_px)
