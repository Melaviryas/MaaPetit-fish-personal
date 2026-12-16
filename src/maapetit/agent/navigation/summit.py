"""Two painted lanes and inward-facing double T markers on normalized game frames."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from itertools import combinations

import cv2
import numpy as np

from maapetit.agent.navigation.line_contour import LineContour2DPlan


def segments(row):
    bounds = np.flatnonzero(np.diff(np.pad(row > 0, 1).astype(np.int8)))
    return list(zip(bounds[::2], bounds[1::2]))


def double_t(mask, x, width, foot):
    """Both bars must have two short legs below, but no continuation above."""
    bars = []
    for y in range(max(1, foot - 315), foot, 3):
        w = width(y)
        if w < 29:
            continue
        cx = x(y)
        for a, b in segments(mask[y]):
            if 1.45*w < b-a < 2.55*w and abs((a+b)/2-cx) < .28*w:
                if not bars or y-bars[-1][1] > 6:
                    bars.append([y, y])
                bars[-1][1] = y
                break

    def leg(y, sign):
        c = round(x(y)+sign*.5*width(y))
        r = max(3, round(.1*width(y)))
        return 0 <= y < len(mask) and mask[y, max(0,c-r):c+r+1].mean() > 65

    for (a,b),(c,d) in zip(bars,bars[1:]):
        w = width(c)
        if not (.4*w < c-a < 1.32*w and 0 < foot-d < 1.65*w):
            continue
        if not (2 <= b-a <= .4*w and 2 <= d-c <= .4*w):
            continue
        if all(leg(int(bottom+.18*w),s) and not leg(int(top-.14*w),s)
               for top,bottom in ((a,b),(c,d)) for s in (-1,1)):
            return True
    return False


def marker_distance(mask, foot, observation=None):
    """Find both T rows even when the longitudinal fit is lost at the end."""
    px, py = foot
    left, top = max(0, px - 310), max(0, py - 450)
    roi = mask[top:py, left:px + 310]
    if not roi.size:
        return None
    # Bridge tile seams before removing short horizontal strokes.
    joined = cv2.morphologyEx(roi, cv2.MORPH_CLOSE, np.ones((1, 17), np.uint8))
    bars = cv2.morphologyEx(joined, cv2.MORPH_OPEN, np.ones((1, 62), np.uint8))
    contours = cv2.findContours(bars, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
    rows = []
    for contour in contours:
        (x, y), (w, h), angle = cv2.minAreaRect(contour)
        if h > w:
            w, h, angle = h, w, angle - 90
        if 63 <= w <= 440 and 2 <= h <= .22*w and abs(angle) < 19 and abs(x+left-px) < .45*w:
            rows.append((y+top, x+left, w, h, math.tan(math.radians(angle))))

    def stem(row, sign, direction):
        y, x, w, h, slope = row
        dx = sign * w/4
        cx = round(x + dx)
        cy = round(y + slope*dx + direction*(h/2 + .075*w))
        r = max(3, round(.055*w))
        patch = mask[max(0, cy-r):max(0,cy+r+1), max(0, cx-r):cx+r+1]
        return patch.size > 0 and patch.mean() > 57

    best = None
    for far, near in combinations(sorted(rows), 2):
        y, x, w, _, slope = near
        if not (.16*w <= y-far[0] <= .72*w and abs(x-far[1]) < .24*w
                and .55*w <= far[2] <= 1.22*w and abs(slope-far[4]) < .18):
            continue
        legs = [(stem(row, side, 1), stem(row, side, -1))
                for row in (far, near) for side in (-1, 1)]
        if sum(below and not above for below, above in legs) >= 3 and not any(a for _, a in legs[:2]):
            distance = (py-y) / w
            if best is None or distance < best:
                best = distance
                if observation is not None:
                    observation.update(end_px=float(py-y),bars=[round(far[0]),round(y)])
    return best


def _original_plan(frame, segmentation=None, *, foot=(640,450), observation=None, turn_px=None) -> LineContour2DPlan:
    px, py = foot
    hsv = cv2.cvtColor(frame[:,:,:3], cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, np.array([0,0,138],np.uint8), np.array([179,85,255],np.uint8))
    info = observation if observation is not None else {}
    info.clear()
    marker = marker_distance(mask, foot, info)
    if observation is not None:
        observation["marker"] = marker
    if marker is not None and (marker <= .87 if turn_px is None else info["end_px"] <= turn_px):
        return LineContour2DPlan(False, True)
    if segmentation is not None and segmentation.shape[:2] == mask.shape:
        mask[segmentation.squeeze() > 0] = 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3,3),np.uint8))
    samples = []
    for y in range(max(1,py-330),min(len(mask),py+175),6):
        runs = [((a+b)*.5,b-a) for a,b in segments(mask[y])
                if 4 <= b-a <= 46 and abs((a+b)*.5-px) < 445]
        pairs = []
        for (a,wa),(b,wb) in combinations(runs,2):
            w = b-a
            if 32 <= w <= 210 and max(wa,wb) <= 2.1*min(wa,wb) and .065*w <= (wa+wb)/2 <= .32*w:
                pairs.append(((a+b)*.5,w))
        if pairs:
            prev, size = samples[-1][1:] if samples else (px,95)
            mid, gap = min(pairs,key=lambda p:abs(p[0]-prev)+abs(p[1]-size))
            samples.append((y,mid,gap))
    lost = LineContour2DPlan(False,False)
    if len(samples)<7:
        return lost
    rows = np.asarray(samples)
    for _ in range(2):
        ys, mids, gaps = rows.T
        if np.ptp(ys)<42 or min(abs(ys-py))>185:
            return lost
        slope, intercept = np.polyfit(ys,mids,1)
        growth, base = np.polyfit(ys,gaps,1)
        keep = (abs(mids-(slope*ys+intercept))<12)&(abs(gaps-(growth*ys+base))<18)
        rows = rows[keep]
        if len(rows)<7:
            return lost
    def x(y):
        return slope*y+intercept
    def width(y):
        return growth*y+base
    if abs(slope)>1.6 or abs(growth)>.38 or not 30<=width(py)<=220:
        return lost
    if marker is None and turn_px is not None:
        # Recheck bars including the semantic line mask before falling back to line geometry.
        marker = marker_distance(mask, foot, info)
        info["marker"] = marker
    end = (info["end_px"] <= turn_px if marker is not None and turn_px is not None
           else double_t(mask,x,width,py))
    if observation is not None:
        # A short white-painted bridge landing must not enable the right-lane leg.
        support = sorted(float(y) for y in rows[:,0] if py-190 <= y <= py+30)
        observation["pair_widths"] = tuple(max(24., min(220., float(width(py-d)))) for d in (0,185,285))
        observation["continuous_pair"] = (len(support) >= 16 and support[-1] >= py-28
            and support[0] <= py-170 and max(b-a for a,b in zip(support,support[1:])) <= 32)
    reach = py-min(rows[:,0])
    if reach < 26 and not end:
        return lost
    def angle(dist):
        return math.degrees(math.atan2(x(py-dist)-px,dist))
    return LineContour2DPlan(True,end,angle(185),angle(285),(x(py),py),
                             (x(py-185),py-185),(x(py-285),py-285),
                             abs(x(py)-px),max(0.,float(reach)),mask_px=int(cv2.countNonZero(mask)))


@dataclass
class SummitGuard:
    gap_limit: float = 3
    confirm: int = 3
    stall_limit: float = 1.5
    corrections: int = 2
    gap: float | None = None
    still: float | None = None
    streak: int = 0
    clear: int = 0
    locked: bool = False
    attempts: int = 0
    marker_frames: int = 0

    votes: list[bool] = field(default_factory=list)
    stop_reason: str = ""

    extension: float = 0.
    progress_hits: int = 0

    def observe(self, plan, now, walking, motion, forward=0.):
        if not self.locked:
            self.votes.append(plan.at_dead_end)
            self.votes = self.votes[-(self.confirm + 2):]
            self.marker_frames = sum(self.votes)
            if self.marker_frames:
                self.still = None
                if self.marker_frames >= self.confirm:
                    self.locked = True
                    self.clear = self.marker_frames = self.streak = 0
                    self.votes.clear()
                    self.gap = now
                    return "turn"
                if plan.at_dead_end or any(self.votes[-2:]):
                    return "hold"
        if self.locked and plan.at_dead_end:
            # Do not walk through a marker if turnaround returned the same view.
            self.gap = now if self.gap is None else self.gap
            self.clear = self.streak = 0
            self.stop_reason = "掉头后仍在终点区域"
            return "stop" if now-self.gap >= self.gap_limit else "hold"
        if self.locked:
            # Keep confirmed progress over stair gaps. Never count blind motion or stationary frames.
            if plan.found and walking and motion >= 2:
                self.clear += 1
            if self.clear >= max(8,self.confirm*2):
                self.locked = False
        if not plan.found or plan.at_dead_end:
            if self.gap is None:
                self.gap = now
                self.extension = 0.
                self.progress_hits = 0
            if walking and forward>=4:
                self.progress_hits += 1
                if self.progress_hits >= 2:
                    self.extension = min(5.,max(self.extension,now-self.gap+2.-self.gap_limit))
            self.streak = 0
        elif self.gap is not None:
            self.streak += 1
            if self.streak >= self.confirm:
                self.gap = None
        if self.gap is not None and now-self.gap >= self.gap_limit+self.extension:
            self.stop_reason = "双线丢失超时"
            return "stop"
        if walking and motion < 2:
            self.still = now if self.still is None else self.still
            if now-self.still >= self.stall_limit:
                self.still = None
                self.attempts += 1
                self.stop_reason = "连续无位移，纠偏次数已用尽"
                return "correct" if self.attempts <= self.corrections else "stop"
        else:
            self.still = None
            if motion >= 5 and self.gap is None:
                self.attempts = 0
        if self.gap is not None:
            return "hold" if self.streak else "straight"
        return "track"


@dataclass
class BankReview:
    # +1 for right and -1 for left, in the patrol camera's coordinate frame.
    side: int = 0
    ready: float = 0
    remaining: int = 0
    blocked_until: float = 0
    deadline: float = 0

    def start(self, caught_x, now, settle, scans):
        self.retrying = False
        self.avoided.clear()
        self.side = -1 if caught_x > 640 else 1
        self.ready = now + settle
        self.deadline = now + 3.5 + settle
        self.remaining = scans

    def finish(self, now):
        self.avoided.clear()
        self.retrying = False
        self.side = 0
        self.blocked_until = now + 1.5

    def accepts(self, x):
        return self.side * (x - 640) > 20

    retrying: bool = False
    avoided: list[tuple[float, float]] = field(default_factory=list)

    def missed(self, fish, now, scans):
        """Budget counts scans, including the one that failed on the opposite bank."""
        if not self.side:
            self.side = -1 if fish.cx < 640 else 1
            self.remaining = scans
            self.retrying = True
            self.avoided.clear()
        self.avoided.append((fish.cx, fish.cy))
        if self.remaining <= 0:
            self.finish(now)
        else:
            self.resume(now, .25)

    def resume(self, now, settle):
        self.ready = now + settle
        self.deadline = self.ready + 3.5

    def eligible(self, fish):
        return self.accepts(fish.cx) and all(
            math.hypot(fish.cx-x, fish.cy-y) > 66 for x, y in self.avoided
        )


def lane_heading(plan):
    # Translation of the entire road must not turn the camera.
    dx = plan.preview_xy[0] - plan.seed_xy[0]
    dy = plan.seed_xy[1] - plan.preview_xy[1]
    return math.degrees(math.atan2(dx, dy))


@dataclass
class Recenter:
    deadline: float
    fallback: str = ""
    tolerance: float = 8.
    offset: float = 32.
    moves: int = 0
    stable: int = 0

    def observe(self, plan, now, confirm):
        if plan.at_dead_end:
            return "marker", 0
        if now >= self.deadline:
            return "stop", 0
        if plan.found and plan.dist_to_line_px <= self.offset and abs(lane_heading(plan)) <= self.tolerance:
            self.stable += 1
            return ("ready" if self.stable >= confirm else "wait"), 0
        self.stable = 0
        if self.moves >= 12:
            return "stop", 0
        if not plan.found:
            # Only retrace the known lateral approach, never push forward blindly.
            if self.moves >= 2 or not self.fallback:
                return "wait", 0
            self.moves += 1
            return self.fallback, .13
        self.moves += 1
        if plan.dist_to_line_px > self.offset:
            return ("right" if plan.seed_xy[0] > 640 else "left"), min(.22, .05+plan.dist_to_line_px*.0009)
        return "yaw", round(max(-95, min(95, lane_heading(plan)*2.5)))


@dataclass
class EndApproach:
    """Keep a short memory of an approaching T, distinct from an ordinary stair gap."""
    warning: float = 400.
    slow: float = 330.
    stop: float = 180.
    seen: float | None = None
    distance: float | None = None

    missing_since: float | None = None

    def observe(self, distance, now, found):
        if found:
            self.missing_since = None
        elif self.missing_since is None:
            self.missing_since = now
        elif self.seen is not None and now-self.missing_since > 1.2:
            return "lost"
        if distance is not None and distance <= self.warning:
            self.seen, self.distance = now, distance
            if distance <= self.stop:
                return "end"
        elif self.seen is None:
            return "road"
        elif now-self.seen > 1.2:
            if not found or (self.distance is not None and self.distance <= self.stop+45):
                return "lost"
            self.seen = self.distance = None
            return "road"
        if not found or (distance is None and self.distance is not None and self.distance <= self.stop+45):
            return "wait"
        return "walk" if self.distance is not None and self.distance <= self.slow else "warn"


def bank_geometry(water, side):
    """Water on the same row as the player, excluding cross-path and pond corners."""
    if water is None or not water.size:
        return None
    h, w = water.shape[:2]
    y = round(450*h/720)
    a,b = sorted((round((640+side*42)*w/1280),round((640+side*390)*w/1280)))
    strip = water[:,a:b]
    if side < 0:
        strip = strip[:,::-1]
    # A little segmentation noise must not create or close a whole pond.
    rows = np.count_nonzero(strip,axis=1) >= max(5,round(50*w/1280))
    if rows.ndim != 1:
        rows = rows.reshape(-1)
    edges = np.flatnonzero(np.diff(np.pad(rows.astype(np.int8),1)))
    band = next(((int(top),int(bot)) for top,bot in zip(edges[::2],edges[1::2]) if top<=y<bot),None)
    if band is None:
        return None
    top,bot = band
    pad = max(1,round(16*h/720))
    near = strip[max(0,y-pad):y+pad]
    wet = (near>0).reshape(len(near),-1).mean(axis=0)>.67
    spans = [(l,r) for l,r in segments(wet) if r-l >= max(3,round(16*w/1280))]
    if not spans:
        return None
    distance = 42+round(int(spans[0][0])*1280/w)
    return (round(top*720/h),round(bot*720/h),distance)


def safe_bank(fish, water, margin=30):
    side = 1 if fish.cx > 640 else -1
    geo = bank_geometry(water,side)
    if geo is None:
        return False
    top,bot,edge = geo
    return (top+margin <= 450 <= bot-margin and top-8 <= fish.cy <= bot+8
            and edge < abs(fish.cx-640)+25)


def reverse_lock(runtime, adapter, camera, planner, pitch, trace, samples, confirm=4, tolerance=8, retries=2, *, max_offset=85):
    """Sweep a bounded angle, then verify reverse lane *after* resetting pitch."""
    for attempt in range(retries+1):
        if attempt:
            trace(f"掉头校正 {attempt}/{retries}")
        steps = ([180]*9 + [90]*24) if not attempt else ([-85]*11+[85]*20 if attempt%2 else [85]*11+[-85]*20)
        for idx, delta in enumerate(steps):
            if runtime.stopped:
                return False
            camera(runtime.controller,delta,0)
            runtime.sleep(.065)
            if not attempt and idx < 8:
                continue
            frame = runtime.capture()
            if frame is None:
                continue
            plan = planner(frame)
            samples.append((frame,plan))
            del samples[:-4]
            if not plan.found or plan.at_dead_end or plan.reach_px < 112 or abs(lane_heading(plan)) > 24:
                continue
            pitch(runtime,adapter,steps=2,dy_step=160,camera_move_fn=camera)
            streak = 0
            for _ in range(confirm+5):
                if runtime.stopped:
                    return False
                runtime.sleep(.085)
                frame = runtime.capture()
                if frame is None:
                    break
                plan = planner(frame)
                samples.append((frame,plan))
                del samples[:-4]
                if not plan.found or plan.at_dead_end or plan.reach_px < 100:
                    break
                heading = lane_heading(plan)
                if abs(heading)>tolerance:
                    camera(runtime.controller,round(max(-96,min(96,heading*2.5))),0)
                    streak = 0
                elif plan.dist_to_line_px > max_offset:
                    break
                else:
                    streak += 1
                trace(f"反向双线 {streak}/{confirm} 航向 {heading:+.1f}° 偏移 {plan.dist_to_line_px:.0f}px")
                if streak >= confirm:
                    return True
    return False

def summit_plan(frame, segmentation=None, *, foot=(640,450), observation=None, turn_px=None) -> LineContour2DPlan:
    plan = _original_plan(frame,segmentation,foot=foot,observation=observation,turn_px=turn_px)
    if plan.at_dead_end or plan.found or turn_px is None:
        return plan
    # Blue illumination tints white paint. Look for two narrow, bright bands with
    # darker soil between them, avoiding broad stone paving and horizontal stairs.
    px,py = foot
    hsv = cv2.cvtColor(frame[:,:,:3],cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv,np.array([0,0,212],np.uint8),np.array([179,111,255],np.uint8))
    pairs=[]
    for y in range(max(1,py-315),min(len(mask),py+165),5):
        runs=[((l+r)/2,r-l) for l,r in segments(mask[y]) if 5<=r-l<=38 and abs((l+r)/2-px)<175]
        options=[]
        for (l,w1),(r,w2) in combinations(runs,2):
            gap=r-l
            if 48<=gap<=172 and max(w1,w2)<=2*min(w1,w2) and .07*gap<=(w1+w2)/2<=.32*gap:
                if hsv[y,round((l+r)/2),2]<198:
                    options.append(((l+r)/2,gap))
        if options:
            mid,width=min(options,key=lambda t:abs(t[0]-px)+abs(t[1]-92))
            pairs.append((y,mid,width))
    if len(pairs)<12:
        return plan
    ys,mid,width=np.asarray(pairs).T
    keep=(abs(mid-np.median(mid))<30)&(abs(width-np.median(width))<30)
    if keep.sum()<12:
        return plan
    ys,mid,width=ys[keep],mid[keep],width[keep]
    slope,base=np.polyfit(ys,mid,1)
    if np.ptp(ys)<80 or ys.min()>py-55 or ys.max()<py-170 or abs(slope)>.34:
        return plan
    if np.median(abs(mid-(slope*ys+base)))>5 or abs(base+slope*py-px)>100:
        return plan
    def x(y):
        return float(base+slope*y)
    def angle(d):
        return math.degrees(math.atan2(x(py-d)-px,d))
    if observation is not None:
        observation["night_pair"]=True
    return LineContour2DPlan(True,False,angle(185),angle(285),(x(py),py),
        (x(py-185),py-185),(x(py-285),py-285),abs(x(py)-px),float(py-ys.min()),mask_px=int(cv2.countNonZero(mask)))


def forward_progress(prev, cur):
    # Track the terrain beside the avatar. Reject horizontal corrections,
    # stationary HUD elements and motion isolated to one animated feature.
    def channel(frame):
        return cv2.resize(cv2.cvtColor(frame[:,:,:3],cv2.COLOR_BGR2GRAY),(640,360))
    old,new=channel(prev),channel(cur)
    region=np.zeros_like(old)
    region[70:317,154:284]=region[70:317,356:486]=255
    pts=cv2.goodFeaturesToTrack(old,90,.012,9,mask=region)
    if pts is None or len(pts)<6:
        return 0.
    dst,status,err=cv2.calcOpticalFlowPyrLK(old,new,pts,np.empty_like(pts),winSize=(25,25),maxLevel=3)
    if dst is None or status is None or err is None:
        return 0.
    shift=(dst-pts).reshape(-1,2)*2
    dx,dy=shift.T
    good=(status.ravel()>0)&(err.ravel()<22)&(dy>=2)&(dy<155)&(abs(dx)<dy*.55+3)
    if good.sum()<6:
        return 0.
    median=float(np.median(dy[good]))
    agreed=good&(abs(dy-median)<max(4.,median*.35))
    if agreed.sum()<6 or np.ptp(pts.reshape(-1,2)[agreed,0])<70:
        return 0.
    return median
