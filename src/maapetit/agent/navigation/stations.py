"""Station selection in normalized 1280x720 frames. No input is sent from here."""
from dataclasses import dataclass
import math
import cv2
import numpy as np
from .summit import bank_geometry, segments
from .line_contour import LineContour2DPlan

COMBOS = ("WA/WD", "WSA/WSD", "SA/SD", "SWA/SWD")


def facing_keys(combo, side):
    letters = (combo if combo in COMBOS else COMBOS[0]).split("/")[int(side > 0)]
    return tuple(dict(W="forward", S="backward", A="left", D="right")[k] for k in letters)


def row_center(water):
    left, right = (bank_geometry(water, side) for side in (-1, 1))
    if left is None or right is None:
        return None
    top, bottom = max(left[0], right[0]), min(left[1], right[1])
    if bottom-top < 105 or abs(left[0]-right[0]) > 100 or abs(left[1]-right[1]) > 120:
        return None
    return top + .46*(bottom-top)


@dataclass
class Stations:
    ring: bool
    stage: str = "A"
    side: int = 0
    facing: int = 0
    served: bool = False
    travel: float = 0
    empty: int = 0
    attempts: int = 0
    failures: int = 0
    corner_votes: int = 0
    last_center: float = 0.
    absent: int = 0
    exited: bool = False
    ticks: int = 0
    previous_center: float | None = None
    reason: str = "等待水域"

    def straight_arrival(self, center):
        # A new row enters from above. Keep the separator edge latched until its middle passes.
        before = self.previous_center
        self.previous_center = center
        if self.served:
            self.ticks += 1
            if center is None:
                self.absent += 1
                self.reason = "横向隔断或水域缺失"
                return False
            if center >= 500:
                self.exited = True
            reset = self.last_center-center > 85
            edge = (self.exited or self.absent >= 1) and center < 413
            jumped = self.exited and self.absent >= 1 and center < 485
            if self.ticks >= 2 and (reset or edge or jumped or self.travel > 430):
                self.served = False
                self.reason = "确认换排"
            self.absent = 0
        if center is None:
            return False
        self.last_center = center
        if self.served:
            self.reason = "离开上一站"
            return False
        crossed = before is not None and before < 407 and 504 < center <= 544
        if 407 <= center <= 504 or crossed:
            self.reason = "排中心到站"
            return True
        self.reason = "等待排中心"
        return False

    def arrived(self, water, corner, motion, confirm):
        self.travel += min(45., motion)
        center = row_center(water)
        if not self.ring:
            return self.straight_arrival(center)
        if self.ring and self.stage == "B":
            self.corner_votes = self.corner_votes+1 if corner is not None and -35 <= corner <= 42 else 0
            return self.corner_votes >= confirm
        if self.served:
            self.absent = self.absent+1 if center is None else 0
            crossed = center is not None and self.last_center-center > 100
            if self.travel > 115 and (self.absent >= 2 or crossed or self.travel > 430):
                self.served = False
        if center is not None:
            self.last_center = center
        return not self.served and center is not None and 414 <= center <= 504

    def begin(self):
        self.side = -1
        self.facing = self.empty = self.attempts = self.failures = 0

    def advance(self, scans):
        if self.empty < scans and self.failures < 2 and self.attempts < (2 if self.ring and self.stage=="B" else 10):
            return False
        if self.side < 0 and not (self.ring and self.stage == "B"):
            self.side = 1
            self.attempts = self.empty = self.failures = 0
            return False
        self.side = self.facing = self.absent = self.corner_votes = 0
        self.travel = 0.
        self.exited = False
        self.ticks = 0
        self.served = True
        if self.ring:
            self.stage = {"A":"B", "B":"C", "C":"A"}[self.stage]
            if self.stage == "C":
                self.served = False
        else:
            self.stage = "B" if self.stage == "A" else "A"
        return True


def ring_plan(frame, segmentation=None, *, observation=None) -> LineContour2DPlan:
    """Require a vertical stroke ending in a right-going elbow. A straight gap cannot turn."""
    info = observation if observation is not None else {}
    info.clear()
    hsv = cv2.cvtColor(frame[:,:,:3], cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv,np.array([0,0,155],np.uint8),np.array([179,78,255],np.uint8))
    if segmentation is not None and segmentation.shape[:2]==mask.shape:
        mask[segmentation.squeeze()>0]=255
    mask = cv2.morphologyEx(mask,cv2.MORPH_CLOSE,np.ones((5,5),np.uint8))
    vertical = cv2.morphologyEx(mask,cv2.MORPH_OPEN,np.ones((31,3),np.uint8))
    pts=[]
    for y in range(180,665,6):
        xs=[(l+r)/2 for l,r in segments(vertical[y]>0) if 3<=r-l<=48 and abs((l+r)/2-640)<180]
        if xs:
            pts.append((y,min(xs,key=lambda x:abs(x-640))))
    if len(pts)<13:
        return LineContour2DPlan(False,False)
    ys,xs=np.array(pts).T
    slope,intercept=np.polyfit(ys,xs,1)
    good=np.abs(xs-slope*ys-intercept)<20
    if good.sum()<12 or np.ptp(ys[good])<75:
        return LineContour2DPlan(False,False)
    slope,intercept=np.polyfit(ys[good],xs[good],1)
    def x(y):
        return float(slope*y+intercept)
    if abs(slope)>.48 or abs(x(450)-640)>155:
        return LineContour2DPlan(False,False)
    top=float(ys[good].min())
    bars=[]
    for y in range(max(155,int(top)-25),min(490,int(top)+29),2):
        mid=round(x(y))
        if np.mean(mask[y,mid+3:mid+110]>0)>.83 and np.mean(mask[y,mid-100:mid-18]>0)<.25:
            bars.append(y)
    if len(bars)>=3:
        info["corner"]=450-float(np.median(bars))
    return LineContour2DPlan(True,False,math.degrees(math.atan2(x(265)-640,185)),
        math.degrees(math.atan2(x(165)-640,285)),(x(450),450),(x(265),265),(x(165),165),
        abs(x(450)-640),max(0.,450-top),mask_px=int(cv2.countNonZero(mask)))


@dataclass
class RestartBudget:
    limit: int
    used: int = 0
    stable: int = 0

    def request(self):
        self.stable = 0
        if self.used >= self.limit:
            return False
        self.used += 1
        return True

    def observe(self, tracking, motion):
        if not self.used:
            return False
        self.stable = self.stable+1 if tracking and motion>=2 else 0
        if self.stable < 4:
            return False
        self.used = self.stable = 0
        return True
