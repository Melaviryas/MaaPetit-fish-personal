import base64
import json
import time
from types import SimpleNamespace

import numpy as np

from maapetit.agent import personal, pond_preview
from maapetit.agent.coastal_vision import FishShadow
from maapetit.agent.inland_fishing_vision import (
    pond_decision, is_fish_separated_by_land_barrier, summit_targets,
)
from maapetit.agent.navigation.line_contour import LineContour2DPlan
from maapetit.agent.navigation.summit import BankReview, Recenter, lane_heading


def fish(x):
    return FishShadow(x, 450, 120, 87., (x-12, 445, 24, 10), abs(x-640))


def test_summit_banks_preserve_crossing_rule_and_recheck_distance():
    token = personal._options.set({"summit":True})
    try:
        water = np.zeros((720,1280),np.uint8)
        far, near = fish(1180), fish(900)
        water[:,850:] = 255
        assert is_fish_separated_by_land_barrier(far,water)
        assert pond_decision(far,water,[far],True)[0] == "approach"
        assert not summit_targets([far], water, False)
        water[:,707:] = 255
        assert summit_targets([far,near],water,True) == [near]
        water[:,807:908] = 0
        assert not summit_targets([far], water, True)
        assert not summit_targets([near], None, True)
    finally:
        personal._options.reset(token)


def test_recheck_miss_is_not_success():
    review = BankReview()
    review.start(960, 5, .4, 3)
    review.remaining -= 1
    review.missed(fish(260),9,3)
    assert review.remaining == 2 and not review.retrying
    assert not review.eligible(fish(290)) and review.eligible(fish(430))
    assert not review.eligible(fish(980))
    review.remaining = 0
    review.missed(fish(430),11,3)
    assert not review.side and review.blocked_until > 11
    review.missed(fish(912),13,3)
    assert review.retrying and review.eligible(fish(1050))


def test_recenter_limits_and_separate_heading():
    plan = LineContour2DPlan(True,False,bearing_deg=41,seed_xy=(839,450),
                             preview_xy=(839,165),dist_to_line_px=199)
    assert lane_heading(plan) == 0
    guard = Recenter(10,"left")
    assert guard.observe(plan,1,3)[0]=="right"
    skew = LineContour2DPlan(True,False,seed_xy=(640,450),preview_xy=(530,165))
    action,delta = guard.observe(skew,2,3)
    assert action=="yaw" and delta<0
    center = LineContour2DPlan(True,False,seed_xy=(640,450),preview_xy=(640,165))
    assert [guard.observe(center,i,3)[0] for i in [3,4,5]]==["wait","wait","ready"]
    assert guard.observe(LineContour2DPlan(False,True),6,3)[0]=="marker"
    lost=LineContour2DPlan(False,False)
    guard=Recenter(7,"left")
    assert [guard.observe(lost,i,3)[0] for i in [1,2,3,7]]==["left","left","wait","stop"]


def test_preview_lease_and_read_only_capture(tmp_path,monkeypatch):
    monkeypatch.setattr(pond_preview,"FOLDER",tmp_path)
    file=tmp_path/"preview.json"
    data=dict(key="test",options={"summit":True},stamp=time.time()*1000-8000)
    file.write_text(json.dumps(data))
    assert pond_preview.request() is None
    file.write_text(json.dumps(dict(data,stamp=time.time()*1000)))
    class CaptureOnly:
        cached_image=np.ones((720,1280,3),np.uint8)*100
        def post_screencap(self):
            return SimpleNamespace(wait=lambda:None,succeeded=True)
    runtime=SimpleNamespace(controller=CaptureOnly(),display_profile=None,stopped=False,
                            sleep=lambda _:setattr(runtime,"stopped",True))
    monkeypatch.setattr(pond_preview,"get_inland_segmenter",lambda *args:None)
    monkeypatch.setattr(pond_preview,"detect_inland_fish_shadows",lambda *a,**kw:[fish(900)])
    assert pond_preview.inspect_loop(runtime)
    view=json.loads((tmp_path/"view.json").read_text())
    assert view["key"]=="test" and view["fish"][0]["state"]=="skip"
    assert base64.b64decode(view["image"]).startswith(b"\xff\xd8")
    assert not personal.enabled()


def test_frozen_preview_recalculates_with_one_screencap(monkeypatch):
    frames=[];results=[];requests=iter([(False,560),(True,560),(True,660)])
    def request():
        try:
            freeze,limit=next(requests)
        except StopIteration:
            return None
        return dict(key="key",freeze=freeze,options={"summit":True,"candidate":limit})
    def capture():
        frames.append(1)
        return SimpleNamespace(wait=lambda:None,succeeded=True)
    controller=SimpleNamespace(cached_image=np.ones((720,1280,3),np.uint8)*85,post_screencap=capture)
    runtime=SimpleNamespace(controller=controller,display_profile=None,stopped=False,sleep=lambda _:None)
    monkeypatch.setattr(pond_preview,"request",request)
    monkeypatch.setattr(pond_preview,"publish",lambda key,view:results.append(view))
    monkeypatch.setattr(pond_preview,"get_inland_segmenter",lambda *args:None)
    monkeypatch.setattr(pond_preview,"detect_inland_fish_shadows",lambda *a,**kw:[fish(1220)])
    assert pond_preview.inspect_loop(runtime)
    assert len(frames)==1
    assert [v["ranges"][0] for v in results]==[560,560,660]
    assert results[-1]["image"]==results[0]["image"]
    assert results[1]["fish"][0]["reason"]=="超候选距离"
    assert results[2]["fish"][0]["reason"]!="超候选距离"


def test_failure_and_window_frame(monkeypatch):
    from maapetit.agent.fish_window import unpack
    import cv2
    monkeypatch.setattr(pond_preview,"get_inland_segmenter",lambda *args:None)
    monkeypatch.setattr(pond_preview,"detect_inland_fish_shadows",lambda *a,**kw:[fish(900)])
    raw=np.zeros((720,1280,3),np.uint8)
    marked=pond_preview.annotate_failure(raw,{"summit":True})
    assert np.count_nonzero(marked)>5000 and not raw.any()
    pixels,header,width,height=unpack({"image":base64.b64encode(cv2.imencode('.jpg',marked)[1])})
    assert (width,height)==(1280,720) and pixels.shape==(720,1280,4) and len(header)==40
