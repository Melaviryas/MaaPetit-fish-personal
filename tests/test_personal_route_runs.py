"""Offline replay of the actual patrol loop and per-action diagnostics.

All frames are generated images. No desktop, game client, native input,
network request or persistent user configuration is involved.
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch
import json

import cv2
import numpy as np
import pytest

from maapetit.agent import diagnostics, personal, pond_preview
from maapetit.agent.action import inland_lake_fishing as ilf
from maapetit.agent.coastal_vision import FishShadow
from maapetit.agent.inland_fishing_vision import pond_decision
from maapetit.agent.task_control import TaskStopped

from . import test_inland_lake_fishing as inland
from .test_marked_route import scene
from .test_tree_chopping import _VirtualTileWorld


@pytest.mark.parametrize("station_sign",["none","plus"])
@pytest.mark.parametrize("end_sign",["none","equals"])
def test_each_sign_choice_on_the_same_patrol(station_sign,end_sign):
    """Only W advances the replay, including two slow-capture votes at rest."""
    world = _VirtualTileWorld({(0,y):"path" for y in range(-32,35)}, route_style="line")
    frames = [scene(1,station=(y,) if y else ()) for y in (0,0,0,155,210,288,375,416,458,500,0,0,0,0)]
    for tip in (180,240,312,355,382,415):
        bars = (tip-64,tip-19) if end_sign=="equals" and tip>=312 else ()
        frames.append(scene(1,bars=bars,start=tip))
    hidden = np.zeros_like(frames[0])
    count = step = 0
    homeward = None
    def capture():
        nonlocal count,step,homeward
        count += 1
        assert count < 125,world.logs
        if ord("W") in world._active_key_codes:
            step += 1
        if world.camera_yaw_deg>90:
            if abs(world.camera_yaw_deg-180)>6:
                return hidden
            if homeward is None:
                homeward = step
        return frames[min(step-(homeward or 0),len(frames)-1)]
    def forbidden(*args,**kwargs):
        raise AssertionError("route-only test may neither search nor cast")
    opts:dict[str,object] = dict(summit=True,marked_route=True,fish_side="right",line_count="single",
        station_sign=station_sign,end_sign=end_sign,station_mode=station_sign=="plus",
        detection="distance",test_mode="route",failure_images=False,max_grid_steps=30)
    token=personal._options.set(opts)
    try:
        with patch.object(world,"capture",side_effect=capture), \
             patch.object(ilf.task_time,"monotonic",side_effect=lambda:100+count*.85):
            result=inland.InlandLakeFishingLoopTests()._run_world(world,params=opts,fish_detector_fn=forbidden,aim_side_effect=forbidden)
        assert result.succeeded and result.casts==0 and not world._active_key_codes,world.logs
        assert abs(world.camera_yaw_deg-180)<=6
        assert sum("＋ 第" in line for line in world.logs)==(2 if station_sign=="plus" else 0),world.logs
        assert any("仅巡逻完成" in line for line in world.logs)
    finally:
        personal._options.reset(token)


def test_direction_box_water_and_denied_cast_explained():
    opts={"marked_route":True,"summit":True,"fish_side":"right","detection":"distance",
          "normal":380,"side":430,"lower":520}
    token=personal._options.set(opts)
    try:
        water=np.zeros((720,1280),np.uint8)
        water[120:670,700:1260]=255
        def check(x,y):
            fish=FishShadow(x,y,100,95.,(x-10,y-5,20,10),float(np.hypot(x-640,y-450)))
            return pond_decision(fish,water,[fish],False)
        assert check(420,450)[1]=="非当前右岸"
        assert check(680,450)[1]=="非水面"
        assert check(910,545)[0]=="ready"
        assert "520" in check(1180,450)[1]
        opts["detection"]="box"
        assert "方框外" in check(910,545)[1]
    finally:
        personal._options.reset(token)


def test_actions_share_neither_frames_nor_logs(tmp_path,monkeypatch,capsys):
    policy=diagnostics.image_policy()
    monkeypatch.setattr(diagnostics,"image_policy",lambda:policy)
    monkeypatch.setattr(diagnostics,"ROOT",tmp_path)
    monkeypatch.setattr(pond_preview,"annotate_run_frame",lambda raw,opts:raw.copy())
    context=SimpleNamespace(tasker=SimpleNamespace(stopping=False))

    @personal.personal_run
    def action(self,context,argv):
        for i in range(argv.samples):
            personal.remember_game_frame(np.full((720,1280,3),55+i*15,np.uint8))
        if argv.status=="failed":
            personal.capture_failure([],"过梯无位移 1.57s")
            return False
        if argv.status=="manual":
            raise TaskStopped("任务已停止。")
        return True

    for prefix,status,samples,expected in (("a","failed",7,4),("b","done",2,1),("c","manual",2,1),
                                            ("d","failed",1,1),("e","failed",0,0)):
        session=prefix*32
        argv=SimpleNamespace(custom_action_param=dict(fish_personal=True,run_id=session,mode="fishing_spot"),
                             samples=samples,status=status)
        if status=="manual":
            with pytest.raises(TaskStopped):
                action(None,context,argv)
        else:
            action(None,context,argv)
        events=[json.loads(line[6:]) for line in capsys.readouterr().out.splitlines() if line.startswith("MP041 ")]
        assert all(msg["session"]==session for msg in events)
        end=events[-1]
        assert end["kind"]=="finish" and len(end["images"])==expected
        assert end["missing"]==(samples<4 and status=="failed")
        if status=="failed":
            assert "1.57s" in end["text"]
        if samples:
            assert end["final"]==session+"-3.jpg"
            frame=cv2.imread(str(tmp_path/"debug"/"fish-personal"/end["final"]))
            assert abs(int(frame[200,200,0])-(55+(samples-1)*15))<3
            _,roi=diagnostics.diagnostic_image(frame,full_frame=True)
            assert roi
            x,y,w,h=roi
            assert frame[y+h//2,x+w//2].max()<10
        else:
            assert not end["final"] and "未取得" in end["text"]
        assert not personal.enabled()


@pytest.mark.parametrize("mode",["fishing_inland_lake","fishing_spot","fishing_coastal",
                                 "fishing_bazaar_bridge","fishing_summit","fishing_summit_right","fishing_ring"])
def test_read_only_agent_entry_does_not_create_input_or_stats(mode,monkeypatch):
    values={"mode":mode,"fish_personal":True,"test_mode":"inspect","failure_images":False}
    rt=SimpleNamespace(capture=lambda:scene(1),stopped=False,sleep=lambda _:None,log=lambda _:None)
    monkeypatch.setattr(ilf,"Runtime",lambda *args,**kwargs:rt)
    with patch.object(pond_preview,"_scene_fish",return_value=("测试",[])) as detector, \
         patch.object(pond_preview,"inspect_frame",return_value=dict(road=[],fish=[])) as inspector:
        run=getattr(ilf.SummitTestAction.run,"__wrapped__")
        assert run(None,SimpleNamespace(),SimpleNamespace(custom_action_param=values))
        assert detector.call_count+inspector.call_count==3


def test_caught_frame_validation_stop_uses_protection_reason_and_safe_captures(tmp_path,monkeypatch,capsys):
    from maapetit.agent import task_control

    policy=diagnostics.image_policy()
    monkeypatch.setattr(diagnostics,"image_policy",lambda:policy)
    monkeypatch.setattr(diagnostics,"ROOT",tmp_path)
    monkeypatch.setattr(task_control,"write_message",lambda *args:True)
    tasker=SimpleNamespace(stopping=False)
    tasker.post_stop=lambda:setattr(tasker,"stopping",True)
    context=SimpleNamespace(tasker=tasker,get_node_data=lambda _:None,run_task=lambda *args:None)

    @personal.personal_run
    def action(self,context,argv):
        session=task_control.active_session()
        assert session is not None
        for tone in (33,61,89,117,145):
            valid=np.full((720,1280,3),tone,np.uint8)
            viewport,raw=session.parse_frame(valid)
            personal.remember_game_frame(viewport.normalize(raw))
        # The real session protection sets frame_failure and stops the tasker;
        # simulate the patrol loop's catch boundary without moving the game.
        try:
            session.parse_frame(np.full((900,1200,3),255,np.uint8))
        except task_control.NavigationError:
            personal.remember_message("直线折返已停止",True)
            return False
        raise AssertionError("invalid screenshot did not stop the task")

    with task_control.task_session(context,1) as session:
        assert session is not None
        monkeypatch.setattr(session.evidence,"save",lambda *args,**kwargs:None)
        assert not action(None,context,SimpleNamespace(custom_action_param=dict(
            fish_personal=True,run_id="b"*32,annotate_images=False)))
    events=[json.loads(line[6:]) for line in capsys.readouterr().out.splitlines() if line.startswith("MP041 ")]
    result=events[-1]
    assert result["kind"]=="finish" and result["outcome"]=="failed"
    assert "1200×900" in result["text"] and "手动停止" not in result["text"]
    assert not result["missing"] and len(result["images"])==4
    assert result["final"]==result["images"][-1]
    for filename,tone in zip(result["images"],(61,89,117,145),strict=True):
        frame=cv2.imread(str(tmp_path/"debug"/"fish-personal"/filename))
        assert frame.shape==(720,1280,3)
        assert abs(int(frame[200,200,0])-tone)<3
