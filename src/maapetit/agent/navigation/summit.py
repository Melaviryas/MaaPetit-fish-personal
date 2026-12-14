"""Two painted lanes and inward-facing double T markers on normalized game frames."""
from __future__ import annotations

import math
from dataclasses import dataclass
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


def summit_plan(frame, segmentation=None, *, foot=(640,450)) -> LineContour2DPlan:
    px, py = foot
    hsv = cv2.cvtColor(frame[:,:,:3], cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, np.array([0,0,138],np.uint8), np.array([179,85,255],np.uint8))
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
    end = double_t(mask,x,width,py)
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

    def observe(self, plan, now, walking, motion):
        if self.locked and plan.at_dead_end:
            # Do not walk through a marker if turnaround returned the same view.
            self.gap = now if self.gap is None else self.gap
            self.clear = self.streak = 0
            return "stop" if now-self.gap >= self.gap_limit else "hold"
        if plan.at_dead_end and not self.locked:
            self.marker_frames += 1
            if self.marker_frames >= self.confirm:
                self.locked = True
                self.clear = 0
                self.marker_frames = 0
                self.gap = now
                self.streak = 0
                return "turn"
            return "hold"
        self.marker_frames = 0
        if self.locked:
            self.clear = self.clear+1 if plan.found and not plan.at_dead_end and walking and motion >= 2 else 0
            if self.clear >= max(8,self.confirm*2):
                self.locked = False
        if not plan.found or plan.at_dead_end:
            self.gap = now if self.gap is None else self.gap
            self.streak = 0
        elif self.gap is not None:
            self.streak += 1
            if self.streak >= self.confirm:
                self.gap = None
        if self.gap is not None and now-self.gap >= self.gap_limit:
            return "stop"
        if walking and motion < 2:
            self.still = now if self.still is None else self.still
            if now-self.still >= self.stall_limit:
                self.still = None
                self.attempts += 1
                return "correct" if self.attempts <= self.corrections else "stop"
        else:
            self.still = None
            if motion >= 5 and self.gap is None:
                self.attempts = 0
        if self.gap is not None:
            return "hold" if self.streak else "straight"
        return "track"
