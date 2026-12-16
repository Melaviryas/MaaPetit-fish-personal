"""Offline tests for the independent right-only preset geometry."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from maapetit.agent.navigation.line_contour import LineContour2DPlan
from maapetit.agent.navigation.right_lane import RightLane, on_right_bank
from maapetit.agent.navigation.summit import summit_plan

def test_waits_for_continuous_right_line_then_centers_at_a_gap():
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    frame[120:580, 583:597] = 245
    frame[120:580, 683:697] = 245
    observed = {}
    center = summit_plan(frame, observation=observed,turn_px=180)
    assert center.found and observed["continuous_pair"]
    route = RightLane()
    for _ in range(2):
        assert route.select(center, observed) == center
    right = route.select(center, observed)
    assert route.following_right and right.seed_xy[0] == pytest.approx(690)
    assert not on_right_bank(690, right.seed_xy[0])
    assert on_right_bank(770, right.seed_xy[0])
    assert not on_right_bank(490, right.seed_xy[0])
    assert route.select(center, observed,force_center=True) == center
    assert not route.following_right
    missing = LineContour2DPlan(False, False)
    assert route.select(missing, {}) == missing
    assert route.select(center, observed) == center

def test_short_stair_landing_does_not_select_the_right_lane():
    frame = np.zeros((720,1280,3), dtype=np.uint8)
    frame[374:476, 583:597] = 245
    frame[374:476, 683:697] = 245
    observed = {}
    center = summit_plan(frame, observation=observed,turn_px=180)
    route = RightLane()
    for _ in range(8):
        assert route.select(center, observed) == center
        assert not route.following_right

def test_preset_is_separate_from_classic_and_ring():
    tasks = json.loads((Path(__file__).resolve().parents[1]/"tasks/Fishing.json").read_text())
    per_name = {t["name"]:t for t in tasks["task"]}
    current=lambda name:per_name[name]["pipeline_override"]["MaaPetit_InlandLakeFishing"]["custom_action_param"]
    assert current("fishing_summit_right") == {"summit":True,"right_lane":True}
    assert current("fishing_summit") == {"summit":True}
    assert current("fishing_ring") == {"summit":True,"ring":True}
