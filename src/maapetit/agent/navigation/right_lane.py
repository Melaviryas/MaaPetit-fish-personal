"""Route policy for an outbound/right, inbound/right paired-line pond."""
from __future__ import annotations

from dataclasses import dataclass, replace
import math
from typing import Any

from maapetit.agent.navigation.line_contour import LineContour2DPlan


def on_right_bank(fish_x: float, lane_x: float = 640.) -> bool:
    return fish_x > lane_x + 20.


@dataclass
class RightLane:
    """Wait for a stable runway before following one edge of the paired route."""

    clear: int = 0
    following_right: bool = False

    def reset(self) -> None:
        self.clear = 0
        self.following_right = False

    def select(self, center: LineContour2DPlan, observed: dict[str, Any], *, force_center: bool = False,
               confirm: int = 3) -> LineContour2DPlan:
        widths = observed.get("pair_widths")
        if (force_center or center.at_dead_end or not center.found or widths is None
                or not observed.get("continuous_pair") or center.reach_px < 185):
            self.reset()
            return center
        self.clear += 1
        if self.clear < confirm:
            return center
        self.following_right = True
        seed = (center.seed_xy[0] + widths[0] * .5, center.seed_xy[1])
        target = (center.target_xy[0] + widths[1] * .5, center.target_xy[1])
        preview = (center.preview_xy[0] + widths[2] * .5, center.preview_xy[1])
        px = 640.
        return replace(center, seed_xy=seed, target_xy=target, preview_xy=preview,
                       bearing_deg=math.degrees(math.atan2(target[0]-px, 185.)),
                       preview_bearing_deg=math.degrees(math.atan2(preview[0]-px, 285.)),
                       dist_to_line_px=abs(seed[0]-px))
