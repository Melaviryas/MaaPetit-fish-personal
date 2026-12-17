"""Generated images, an in-memory route and fake inputs. Never call the game."""
from __future__ import annotations

import itertools
import json
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np
import pytest

from maapetit.agent import personal
from maapetit.agent.action import inland_lake_fishing as pond, personal_route
from maapetit.agent.coastal_vision import AimResult, FishShadow
from maapetit.agent.fishing_shared import CastCaught, CastStopped
from maapetit.agent.navigation import pond_stairs as guard
from maapetit.agent.navigation.line_contour import LineContour2DPlan as Plan

from . import test_inland_lake_fishing as native_suite
from .fishing_route_world import _VirtualTileWorld

BASE = dict(mode="fishing_summit", summit=True, marked_route=True, fish_personal=True,
            line_count="single", fish_side="both", station_sign="none", end_sign="none",
            detection="distance", failure_images=False)
ROAD = Plan(True, False, reach_px=223)
TIP = Plan(True, True, reach_px=104)
GAP = Plan(False, True)


def test_only_exact_preset_dispatches_to_the_pond_without_stale_route_filters():
    keys = ("line_count", "fish_side", "station_sign", "end_sign", "detection")
    ctx = SimpleNamespace(tasker=SimpleNamespace(stopping=False))
    for picks in itertools.product(("single", "double"), ("both", "right"), ("none", "plus"),
                                   ("none", "equals"), ("distance", "box")):
        opts = dict(BASE, **dict(zip(keys,picks,strict=True)))
        expected = picks == ("single", "both", "none", "none", "distance")
        assert guard.is_pond_route(opts) == expected
        assert (guard.PondStairs.for_run(opts) is not None) == expected
        argv = SimpleNamespace(custom_action_param=json.dumps(opts), node_name="MaaPetit_PersonalRoute",
                               task_detail=SimpleNamespace(task_id=123))

        def native(*args, **kwargs):
            assert kwargs["maa_task_id"] == 123
            assert not any(personal.options()[name] for name in ("marked_route","summit","station_mode"))
            return SimpleNamespace(succeeded=True)

        with patch.object(personal_route, "Runtime"), patch.object(pond, "run_inland_lake_fishing", side_effect=native) as call, \
                patch.object(personal_route,"run_inland_lake_fishing",return_value=SimpleNamespace(succeeded=True)) as old:
            assert personal_route.PersonalRouteAction.run.__wrapped__(personal_route.PersonalRouteAction(),ctx,argv)
            assert call.call_count == int(expected) and old.call_count == int(not expected)
        assert not personal.options()
    for changes in ({"mode":"fishing_inland_lake"},{"wood_stairs":False},{"right_lane":True},{"ring":True}):
        assert guard.PondStairs.for_run({**BASE,**changes}) is None


def test_scheduled_diagnostics_omit_local_paths_and_keep_one_validated_session(capsys):
    opts = dict(BASE, _session="untrusted", scheduled=True, radiant_screenshot_dir="local/shots",
                radiant_screenshot_mask_uid=True)
    argv = SimpleNamespace(custom_action_param=json.dumps(opts), task_detail=SimpleNamespace(task_id=123))
    ctx = SimpleNamespace(tasker=SimpleNamespace(stopping=False))
    with patch.object(personal_route, "Runtime"), patch.object(pond, "run_inland_lake_fishing",
            return_value=SimpleNamespace(succeeded=True)) as call:
        assert personal_route.PersonalRouteAction.run.__wrapped__(personal_route.PersonalRouteAction(),ctx,argv)
    events = [json.loads(line[6:]) for line in capsys.readouterr().out.splitlines() if line.startswith("MP041 ")]
    assert events[0]["kind"] == "start" and events[-1]["kind"] == "finish"
    assert events[0]["scheduled"]["radiant_screenshot_mask_uid"] is True
    assert "radiant_screenshot_dir" not in events[0]["scheduled"]
    actual = call.call_args.args[2]
    assert actual["radiant_screenshot_dir"] == "local/shots"
    assert len(actual["_session"]) == 32
    assert {event["session"] for event in events} == {actual["_session"]}


def _run_lake(wood, interrupt):
    world = _VirtualTileWorld({(0,y):"path" for y in range(0,-6,-1)}, route_style="line")
    opts = dict(mode="fishing_inland_lake", fish_personal=True,max_catches=1,max_grid_steps=20)
    if wood is not None:
        opts = guard.pond_options({**opts,**BASE,"wood_stairs":wood})
    fish = FishShadow(cx=380,cy=330,area_px=900,peak_contrast=75,box=(350,310,60,40),
                      dist_to_player=275,is_gold=False,source="ai_fish")
    calls=[]
    def aim(*_args,**kwargs):
        calls.append(kwargs["initial_target"].cx)
        return AimResult("hit_cast",world.capture(),drop_xy=(380,330))
    def reel(*_args,**_kwargs):
        if interrupt:
            world.stopped=True
            return CastStopped()
        return CastCaught(name="鲫鱼")
    token=personal._options.set(opts)
    try:
        result=native_suite.InlandLakeFishingLoopTests()._run_world(
            world, params=opts, fish_detector_fn=lambda _: [fish] if world.wy<-.5 else [],
            aim_side_effect=aim, reel_side_effect=reel)
        assert calls == [380]
        assert result.catches == int(not interrupt) and not world._active_key_codes
        if interrupt and wood is not None:
            assert any("已松竿 1 次，完成抛收流程 0 次" in line for line in world.logs)
        return result.catches, result.casts, result.succeeded, world.wy
    finally:
        personal._options.reset(token)


@pytest.mark.parametrize("interrupt",[True, False])
def test_flat_route_cast_and_stop_match_the_original(interrupt):
    original = _run_lake(None, interrupt)
    assert original == _run_lake(False, interrupt) == _run_lake(True, interrupt)


def timber():
    frame = np.full((720,1280,3),(30,145,40),np.uint8)
    frame[115:305,595:685] = (60,160,206)
    for y in range(120,300,22):
        frame[y:y+4,595:685] = (25,65,87)
    return frame


def test_visual_gate_is_not_triggered_by_a_stripe_or_adjacent_steps():
    frame=timber()
    assert guard.stair_evidence(frame)=="上行"
    assert guard.stair_evidence(cv2.resize(frame,(1920,1200)))=="上行"
    assert not guard.stair_evidence(np.roll(frame,172,axis=1))
    blank=np.zeros_like(frame)
    blank[208:239,530:745]=255
    assert not guard.stair_evidence(blank)


def test_downward_lip_needs_both_oriented_rails_and_a_lane_on_either_side():
    frame=np.full((720,1280,3),(34,142,48),np.uint8)
    frame[144:281,632:648]=255
    frame[475:600,632:648]=255
    for x in (534,729):
        assert guard.stair_evidence(frame)==""
        frame[127:306,x:x+23]=(32,69,94)
        for y in range(137,300,29):
            frame[y:y+12,x:x+23]=(81,146,184)
    assert guard.stair_evidence(frame)=="下行"
    frame[135:285,630:650]=0
    assert not guard.stair_evidence(frame)


class Fake:
    stopped=False
    pivoting=at_corner=walking=False
    walk_seconds=0.
    interrupt=False
    def start_walk(self, _):
        assert not self.walking
        self.walking=True
    def wait(self, d, *, restore):
        assert self.walking and 0<d<=.22 and not restore
        if self.interrupt:
            raise RuntimeError("lost focus")
    def stop_walk(self, _):
        self.walking=False
    def sync_sprint(self, *args, want):
        assert not want
    def log(self, *_):pass
    def sleep(self, *_):pass


@pytest.mark.parametrize("continuous,stagger", [(False, 0), (True, 0), (False, 16), (True, 16)])
def test_downward_gate_with_real_planner_and_far_white_track(continuous, stagger):
    frame = np.full((720, 1280, 3), (34, 142, 48), np.uint8)
    frame[144:281, 632:648] = frame[475:600, 632:648] = 255
    if continuous:
        frame[281:475, 632:648] = 255
    for i, x in enumerate((534, 729)):
        frame[127:307, x:x+23] = (32, 69, 94)
        for y in range(137 + i * stagger, 289 + i * stagger, 29):
            frame[y:y+10, x:x+23] = (81, 146, 184)
    mask = (cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY) > 214).astype(np.uint8) * 255
    plan = pond.plan_white_line_contour_2d(frame, seg_white_line_mask=mask)
    assert plan.found and not plan.at_dead_end and plan.reach_px >= 190
    stairs = guard.PondStairs.for_run(BASE)
    runtime = Fake()
    verdicts = [stairs.step(runtime,runtime,runtime,frame,plan,t) for t in (0.,.2)]
    positive = not continuous and not stagger
    assert guard.stair_evidence(frame) == ("下行" if positive else "")
    assert verdicts == (["wait", "walk"] if positive else ["pass", "pass"])
    assert not runtime.walking


def test_stairs_require_two_votes_progress_and_consecutive_relock(monkeypatch):
    runtime=Fake()
    deck=timber()
    flat=np.zeros_like(deck)
    stairs=guard.PondStairs.for_run(BASE)
    tick=lambda img,plan,t: stairs.step(runtime,runtime,runtime,img,plan,t)
    monkeypatch.setattr(guard,"forward_progress",lambda *_: 55.)
    assert tick(flat,TIP,0)=="pass"
    assert tick(deck,ROAD,.1)=="pass"  # far steps do not suppress fishing
    assert tick(deck,GAP,.2)=="wait"
    assert tick(deck,GAP,.3)=="walk"
    assert tick(flat,ROAD,.6)=="walk"  # 55px is insufficient
    assert tick(flat,ROAD,.9)=="wait"
    assert tick(flat,ROAD,1.0)=="wait"
    assert tick(flat,ROAD,1.1)=="pass"
    assert not stairs.phase and not runtime.walking


def test_short_landing_does_not_renew_total_deadline(monkeypatch):
    runtime=Fake()
    deck=timber()
    stairs=guard.PondStairs.for_run(dict(BASE,stair_total=4))
    tick=lambda plan,t: stairs.step(runtime,runtime,runtime,deck,plan,t)
    monkeypatch.setattr(guard,"forward_progress",lambda *_: 71.)
    assert tick(TIP,0)=="wait" and tick(GAP,.1)=="walk"
    assert tick(ROAD,.5)=="walk" and tick(GAP,.8)=="walk"
    assert stairs.segment==.8 and stairs.first==.1
    assert tick(GAP,4.15)=="stop" and "总上限" in stairs.reason
    assert not runtime.walking


def test_stalled_and_interrupted_pulses_release_forward():
    deck=timber()
    for interrupt in (False, True):
        runtime=Fake()
        runtime.interrupt=interrupt
        stairs=guard.PondStairs.for_run(BASE)
        tick=lambda plan,t: stairs.step(runtime,runtime,runtime,deck,plan,t)
        assert tick(TIP,0)=="wait"
        if interrupt:
            with pytest.raises(RuntimeError,match="lost focus"):
                tick(GAP,.2)
        else:
            assert tick(GAP,.2)=="walk"
            assert tick(GAP,1.8)=="stop" and "未确认前进" in stairs.reason
        assert not runtime.walking
