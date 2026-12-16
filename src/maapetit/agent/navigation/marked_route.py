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


def _pieces(mask, vertical):
    shape = (3, 45) if vertical else (51, 3)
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
            slope, offset = np.polyfit(ys+y, xs+x, 1)
            result.append((float(slope), float(offset), y, y+h))
        else:
            result.append((x, x+w, y+(h-1)*.5, w))
    return result


def marked_view(mask: Frame, lines: int = 2, right: bool = False) -> tuple[LineContour2DPlan,LineContour2DPlan,RouteSign | None]:
    """Return separate center/follow plans. Road crops never depend on the fish search band."""
    vertical = []
    for slope, offset, low, high in _pieces(mask, True):
        at_foot = slope * 450 + offset
        if abs(at_foot-640) <= 185 and low <= 451 and high >= 370:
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
                abs(seed[0]-640),float(reach))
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
        station_at_feet = sign is not None and sign.kind == "station" and sign.y >= 400
        self.clear = 0 if station_at_feet else self.clear+1
        if self.clear >= 4:
            self.suppress = False


def in_fish_band(y, height=720):
    return .21*height <= y <= .73*height
